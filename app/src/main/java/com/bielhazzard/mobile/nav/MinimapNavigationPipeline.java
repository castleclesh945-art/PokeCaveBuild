package com.bielhazzard.mobile.nav;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Joins minimap artwork motion, calibrated relative position, and conservative
 * terrain observations. Position is available only after calibration and a
 * trustworthy sequence of frames.
 */
public final class MinimapNavigationPipeline {
    private final MinimapScaleCalibration calibration;
    private final MinimapPositionTracker position;
    private MinimapRegion.Crop calibrationBaseline;
    private long calibrationBaselineTime;
    private static final long MAX_CALIBRATION_STEP_NANOS = 30_000_000_000L;
    private final MinimapMapBuilder mapBuilder;
    private final RouteRehearsal rehearsal;
    private static final long MAX_FRAME_GAP_NANOS = 1_500_000_000L;
    private static final long MAX_BLURRED_FRAME_GAP_NANOS = 500_000_000L;
    private static final int MAX_LANDMARKS = 128;
    private static final double MAX_LANDMARK_ERROR = 5.0;
    private static final double LANDMARK_SQM_TOLERANCE = 0.15;
    private final Map<AStarPlanner.Cell, Landmark> landmarks = new LinkedHashMap<>();
    private static final class Landmark {
        final MinimapRegion.Crop crop;
        final double offsetX;
        final double offsetY;

        Landmark(MinimapRegion.Crop crop, double offsetX, double offsetY) {
            this.crop = crop;
            this.offsetX = offsetX;
            this.offsetY = offsetY;
        }
    }

    private boolean positionFresh;
    private boolean awaitingCalibrationMotion;
    private MinimapRegion.Crop latestCrop;
    private double confidence;
    private AStarPlanner.Cell pendingLandmark;
    private long pendingLandmarkTime;
    private MinimapRegion.Crop previousStreamCrop;
    private long previousStreamTime;
    private boolean awaitingClearFrame;

    public MinimapNavigationPipeline(MinimapScaleCalibration calibration,
                                     int mapWidth, int mapHeight) {
        if (calibration == null) throw new IllegalArgumentException("calibration");
        this.calibration = calibration;
        this.rehearsal = new RouteRehearsal(mapWidth, mapHeight);
        this.position = new MinimapPositionTracker(calibration);
        this.mapBuilder = new MinimapMapBuilder(
                mapWidth, mapHeight, mapWidth / 2, mapHeight / 2);
    }

    /**
     * Takes before/after snapshots around one user-confirmed step east, then
     * one south. The final sample also establishes a relative origin.
     */
    public synchronized String calibrationStep(MinimapRegion.Crop crop, long frameTime, long now) {
        awaitingCalibrationMotion = false;
        if (calibration.isReady()) return "Escala calibrada. Reinicie a captura para recalibrar.";
        if (crop == null || frameTime <= 0 || now < frameTime || now - frameTime > MAX_FRAME_GAP_NANOS) {
            calibrationBaseline = null;
            return "Aguardando quadro recente do minimapa.";
        }
        boolean horizontal = calibration.pixelsPerSqmX() == 0;
        String direction = horizontal ? "leste" : "sul";
        if (calibrationBaseline == null || frameTime - calibrationBaselineTime > MAX_CALIBRATION_STEP_NANOS) {
            calibrationBaseline = crop.snapshot();
            calibrationBaselineTime = frameTime;
            return "Ande exatamente 1 SQM para " + direction + " e toque em Calibrar.";
        }
        if (frameTime <= calibrationBaselineTime) return "Aguarde um novo quadro do minimapa.";
        MinimapMotionEstimator.Estimate motion = MinimapMotionEstimator.estimate(calibrationBaseline, crop);
        if (motion.valid && motion.mapDxPixels == 0 && motion.mapDyPixels == 0) {
            awaitingCalibrationMotion = true;
            return crop.stride > 1
                    ? "Cena sem deslocamento (0 px). Tente em área onde a câmera acompanha o personagem."
                    : "Minimapa sem deslocamento (0 px). Tente Calibrar Cena.";
        }
        calibrationBaseline = null;
        if (!motion.valid || motion.confidence < NavigationEngine.MIN_CONFIDENCE
                || !calibration.addSample(motion.mapDxPixels, motion.mapDyPixels,
                        horizontal ? 1 : 0, horizontal ? 0 : 1, motion.confidence, motion.matchedBlocks)) {
            return "Passo sem leitura confiável. Toque em Calibrar para tentar " + direction + " novamente.";
        }
        if (!calibration.isReady()) {
            return "Eixo horizontal calibrado. Toque em Calibrar para iniciar o eixo vertical.";
        }
        resetPosition();
        previousStreamCrop = crop;
        previousStreamTime = frameTime;
        position.update(0, 0, motion.confidence, motion.matchedBlocks, frameTime);
        positionFresh = true;
        latestCrop = crop;
        confidence = motion.confidence;
        rememberVerifiedLandmark(0, 0);
        return "Escala calibrada. Origem relativa 0,0 registrada.";
    }

    public synchronized boolean awaitingCalibrationMotion() {
        return awaitingCalibrationMotion;
    }

    public synchronized int calibrationPhase() {
        if (calibration.isReady()) return 4;
        int axis = calibration.pixelsPerSqmX() == 0 ? 0 : 2;
        return axis + (calibrationBaseline == null ? 0 : 1);
    }

    public synchronized void resetCalibration() {
        calibration.reset();
        resetPosition();
    }

    /**
     * Consumes a capture frame. A missing crop, changed geometry, or a long gap
     * breaks the chain. The next frame can start a new pair, but cannot restore
     * the old position without landmark evidence.
     */
    public synchronized Update acceptFrame(MinimapRegion.Crop crop, long timestampNanos) {
        if (timestampNanos <= previousStreamTime) return unavailable(null, "Quadro antigo descartado.");
        MinimapRegion.Crop previous = previousStreamCrop;
        long gap = timestampNanos - previousStreamTime;
        previousStreamCrop = crop;
        previousStreamTime = timestampNanos;
        if (crop == null || previous == null || gap > MAX_FRAME_GAP_NANOS
                || !MinimapMotionEstimator.sameGeometry(previous, crop)) {
            invalidatePosition();
            pendingLandmark = null;
            pendingLandmarkTime = 0;
            return unavailable(null, crop == null
                    ? "Minimapa indisponível." : "Aguardando sequência estável do minimapa.");
        }

        MinimapMotionEstimator.Estimate motion = MinimapMotionEstimator.estimate(previous, crop);
        // A blurry frame during a step should pause input while keeping the
        // last readable image available for the next comparison.
        if (!motion.valid && (positionFresh || awaitingClearFrame)
                && timestampNanos - position.lastTimestampNanos() <= MAX_BLURRED_FRAME_GAP_NANOS) {
            previousStreamCrop = previous;
            positionFresh = false;
            latestCrop = null;
            awaitingClearFrame = true;
            return unavailable(motion, "Aguardando um quadro nítido para confirmar o passo.");
        }
        if (awaitingClearFrame
                && timestampNanos - position.lastTimestampNanos() > MAX_BLURRED_FRAME_GAP_NANOS) {
            invalidatePosition();
        }
        awaitingClearFrame = false;
        Update result = applyMotion(crop, timestampNanos, motion);
        if (result.accepted || !relocalize(crop, timestampNanos)) return result;
        return new Update(true, position.x(), position.y(), confidence, result.motion,
                "Posição recuperada por referência visual.");
    }

    public synchronized void interruptCapture() {
        calibrationBaseline = null;
        awaitingCalibrationMotion = false;
        invalidatePosition();
        previousStreamCrop = null;
        previousStreamTime = 0;
        pendingLandmark = null;
        pendingLandmarkTime = 0;
    }

    /** Processes two consecutive minimap crops. Invalid samples disable tile observation. */
    public synchronized Update update(MinimapRegion.Crop previous,
                                      MinimapRegion.Crop current,
                                      long timestampNanos) {
        return applyMotion(current, timestampNanos, MinimapMotionEstimator.estimate(previous, current));
    }

    private Update applyMotion(MinimapRegion.Crop current, long timestampNanos,
                               MinimapMotionEstimator.Estimate motion) {
        if (!motion.valid || !position.update(motion.mapDxPixels,
                motion.mapDyPixels, motion.confidence,
                motion.matchedBlocks, timestampNanos)) {
            invalidatePosition();
            return unavailable(motion, "Posição sem referência confiável.");
        }
        positionFresh = true;
        latestCrop = current;
        confidence = motion.confidence;
        if (confidence >= MinimapMapBuilder.MIN_TERRAIN_CONFIDENCE) {
            AStarPlanner.Cell cell = new AStarPlanner.Cell(position.x(), position.y());
            if (!landmarks.containsKey(cell)) rememberVerifiedLandmark(position.x(), position.y());
        }
        return new Update(true, position.x(), position.y(), confidence, motion,
                "Posição relativa atualizada.");
    }

    private Update unavailable(MinimapMotionEstimator.Estimate motion, String message) {
        return new Update(false, position.x(), position.y(), 0, motion, message);
    }

    /**
     * Applies a classifier result to a tile offset from the currently tracked
     * player. It is rejected until a fresh, calibrated position was accepted.
     */
    public synchronized boolean observeTile(int offsetX, int offsetY,
                                             int terrain, double confidence) {
        if (!positionFresh) return false;
        return mapBuilder.observe(position.x() + offsetX,
                position.y() + offsetY, terrain, confidence);
    }

    /** Records confirmed occupancy on previously walkable terrain. */
    public synchronized boolean observeTemporaryObstacle(int offsetX, int offsetY,
            double confidence, long expiresAtMillis) {
        if (!positionFresh || !Double.isFinite(confidence)
                || confidence < MinimapMapBuilder.MIN_TERRAIN_CONFIDENCE
                || confidence > 1 || expiresAtMillis < 0 || (offsetX == 0 && offsetY == 0)) return false;
        AStarPlanner.Cell cell = mapBuilder.cell(position.x() + offsetX, position.y() + offsetY);
        if (map().terrain(cell.x, cell.y) != GridMap.FREE) return false;
        map().blockTemporarily(cell.x, cell.y, expiresAtMillis);
        return true;
    }

    /** Call only after independent confirmation of the position and minimap geometry. */
    public synchronized boolean rememberVerifiedLandmark(int x, int y) {
        if (!positionFresh || latestCrop == null || confidence < NavigationEngine.MIN_CONFIDENCE
                || position.x() != x || position.y() != y) return false;
        AStarPlanner.Cell cell = new AStarPlanner.Cell(x, y);
        if (!landmarks.containsKey(cell) && landmarks.size() == MAX_LANDMARKS) {
            landmarks.remove(landmarks.keySet().iterator().next());
        }
        landmarks.put(cell, new Landmark(latestCrop.snapshot(),
                position.cellOffsetX(), position.cellOffsetY()));
        return true;
    }

    /** Restores a cell when matching landmarks agree on its calibrated offset. */
    public synchronized boolean relocalize(MinimapRegion.Crop current, long timestampNanos) {
        if (positionFresh || timestampNanos <= position.lastTimestampNanos()
                || timestampNanos <= pendingLandmarkTime) return false;
        if (current == null) {
            pendingLandmark = null;
            pendingLandmarkTime = timestampNanos;
            return false;
        }
        AStarPlanner.Cell match = null;
        double matchConfidence = 0;
        Landmark bestLandmark = null;
        for (Map.Entry<AStarPlanner.Cell, Landmark> landmark : landmarks.entrySet()) {
            MinimapMotionEstimator.Estimate estimate = MinimapMotionEstimator.estimate(landmark.getValue().crop, current);
            if (!estimate.valid || estimate.confidence < NavigationEngine.MIN_CONFIDENCE
                    || estimate.meanError > MAX_LANDMARK_ERROR) continue;
            double dx = -estimate.mapDxPixels / calibration.pixelsPerSqmX();
            double dy = -estimate.mapDyPixels / calibration.pixelsPerSqmY();
            if (!Double.isFinite(dx) || !Double.isFinite(dy)
                    || Math.abs(dx) > 4 || Math.abs(dy) > 4
                    || Math.abs(dx - Math.round(dx)) > LANDMARK_SQM_TOLERANCE
                    || Math.abs(dy - Math.round(dy)) > LANDMARK_SQM_TOLERANCE) continue;
            AStarPlanner.Cell candidate = new AStarPlanner.Cell(
                    landmark.getKey().x + (int)Math.round(dx),
                    landmark.getKey().y + (int)Math.round(dy));
            if (match != null && !match.equals(candidate)) {
                pendingLandmark = null;
                pendingLandmarkTime = timestampNanos;
                return false;
            }
            match = candidate;
            if (estimate.confidence > matchConfidence) {
                matchConfidence = estimate.confidence;
                bestLandmark = landmark.getValue();
            }
        }
        boolean confirmed = match != null && match.equals(pendingLandmark)
                && timestampNanos - pendingLandmarkTime <= 1_500_000_000L;
        pendingLandmark = match;
        pendingLandmarkTime = timestampNanos;
        if (!confirmed || !position.reanchor(match.x, match.y,
                bestLandmark.offsetX, bestLandmark.offsetY, timestampNanos)) return false;
        pendingLandmark = null;
        positionFresh = true;
        latestCrop = current;
        confidence = matchConfidence;
        return true;
    }

    public synchronized NavigationEngine.Decision navigate(NavigationEngine engine,
            long nowNanos, long nowMillis) {
        long frameTime = position.lastTimestampNanos();
        if (!positionFresh || nowNanos < frameTime || nowNanos - frameTime > 1_500_000_000L) {
            invalidatePosition();
            return engine.update(map(), null, 0, nowMillis);
        }
        return engine.update(map(), mapBuilder.cell(position.x(), position.y()), confidence, nowMillis);
    }

    public synchronized String updateRehearsal(long nowNanos, long nowMillis) {
        AStarPlanner.Cell cell = rehearsalCell(nowNanos);
        rehearsal.observe(cell, confidence, nowMillis);
        if (rehearsal.markAutomaticStand(cell)) rememberVerifiedLandmark(position.x(), position.y());
        return rehearsal.status();
    }

    public synchronized String rehearse(String action, long nowNanos) {
        AStarPlanner.Cell cell = rehearsalCell(nowNanos);
        switch (action) {
            case "trace": rehearsal.toggleRecording(cell); break;
            case "stand":
                if (rehearsal.markStand(cell)) rememberVerifiedLandmark(position.x(), position.y());
                break;
            case "simulate": rehearsal.simulate(cell); break;
            default: throw new IllegalArgumentException("Unknown rehearsal action");
        }
        return rehearsal.status();
    }

    public synchronized boolean startDriving(long nowNanos) {
        return startDriving(nowNanos, false);
    }

    public synchronized boolean startDriving(long nowNanos, boolean repeat) {
        return rehearsal.startDriving(rehearsalCell(nowNanos), repeat);
    }

    public synchronized boolean drive(long nowNanos, long nowMillis, java.util.function.IntPredicate send) {
        return rehearsal.drive(rehearsalCell(nowNanos), confidence, previousStreamTime, nowMillis, send);
    }

    public synchronized void stopDriving() {
        rehearsal.stopDriving();
    }

    public synchronized String rehearsalStatus() {
        return rehearsal.status();
    }

    private AStarPlanner.Cell rehearsalCell(long nowNanos) {
        long observed = position.lastTimestampNanos();
        if (!positionFresh || confidence < MinimapMapBuilder.MIN_TERRAIN_CONFIDENCE
                || nowNanos < observed || nowNanos - observed > MAX_FRAME_GAP_NANOS) return null;
        return mapBuilder.cell(position.x(), position.y());
    }

    public synchronized int[] mapCellAt(float screenX, float screenY, long now) {
        MinimapRegion.Crop crop = clickableMinimap(now);
        if (crop == null || !insideMinimap(crop, screenX, screenY)) return null;
        double x = position.x() + position.cellOffsetX()
                + (screenX - crop.left - (crop.width - 1) / 2.0) / calibration.pixelsPerSqmX();
        double y = position.y() + position.cellOffsetY()
                + (screenY - crop.top - (crop.height - 1) / 2.0) / calibration.pixelsPerSqmY();
        return new int[]{(int) Math.round(x), (int) Math.round(y)};
    }

    public synchronized float[] mapScreenPoint(int x, int y, long now) {
        MinimapRegion.Crop crop = clickableMinimap(now);
        if (crop == null) return null;
        float screenX = (float) (crop.left + (crop.width - 1) / 2.0
                + (x - position.x() - position.cellOffsetX()) * calibration.pixelsPerSqmX());
        float screenY = (float) (crop.top + (crop.height - 1) / 2.0
                + (y - position.y() - position.cellOffsetY()) * calibration.pixelsPerSqmY());
        return insideMinimap(crop, screenX, screenY) ? new float[]{screenX, screenY} : null;
    }

    private MinimapRegion.Crop clickableMinimap(long now) {
        return latestCrop != null && latestCrop.stride == 1 && rehearsalCell(now) != null
                ? latestCrop : null;
    }

    private boolean insideMinimap(MinimapRegion.Crop crop, float x, float y) {
        return x >= crop.left && x < crop.left + crop.width
                && y >= crop.top && y < crop.top + crop.height;
    }

    public synchronized boolean writeSavedRoute(java.io.DataOutput out) throws java.io.IOException {
        if (!calibration.isReady() || landmarks.isEmpty() || !rehearsal.writeTrace(out)) return false;
        return writeVisualReference(out, Integer.MAX_VALUE);
    }

    public synchronized boolean writeVisualReference(java.io.DataOutput out, int pixelBudget)
            throws java.io.IOException {
        if (!calibration.isReady() || landmarks.isEmpty()) return false;
        java.util.List<Map.Entry<AStarPlanner.Cell, Landmark>> saved = new java.util.ArrayList<>();
        for (Map.Entry<AStarPlanner.Cell, Landmark> entry : landmarks.entrySet()) {
            int size = entry.getValue().crop.grayscale.length;
            if (size <= pixelBudget) {
                saved.add(entry);
                pixelBudget -= size;
            }
        }
        if (saved.isEmpty()) return false;
        out.writeDouble(calibration.pixelsPerSqmX());
        out.writeDouble(calibration.pixelsPerSqmY());
        out.writeInt(saved.size());
        for (Map.Entry<AStarPlanner.Cell, Landmark> entry : saved) {
            Landmark anchor = entry.getValue();
            MinimapRegion.Crop crop = anchor.crop;
            out.writeInt(entry.getKey().x);
            out.writeInt(entry.getKey().y);
            out.writeDouble(anchor.offsetX);
            out.writeDouble(anchor.offsetY);
            out.writeInt(crop.width);
            out.writeInt(crop.height);
            out.writeInt(crop.left);
            out.writeInt(crop.top);
            out.writeInt(crop.stride);
            out.write(crop.grayscale);
        }
        return true;
    }

    public synchronized void readSavedRoute(java.io.DataInput in) throws java.io.IOException {
        resetCalibration();
        try {
            rehearsal.readTrace(in);
            readLandmarks(in, Long.MAX_VALUE);
        } catch (java.io.IOException error) {
            resetCalibration();
            throw error;
        }
    }

    public synchronized void readVisualReference(java.io.DataInput in, long pixelBudget) throws java.io.IOException {
        resetCalibration();
        try {
            readLandmarks(in, pixelBudget);
        } catch (java.io.IOException error) {
            resetCalibration();
            throw error;
        }
    }

    private void readLandmarks(java.io.DataInput in, long pixelBudget) throws java.io.IOException {
        if (!calibration.restoreScale(in.readDouble(), in.readDouble()))
            throw new java.io.IOException("Invalid saved SQM scale");
        int count = in.readInt();
        if (count < 1 || count > MAX_LANDMARKS) throw new java.io.IOException("Invalid landmark count");
        for (int i = 0; i < count; i++) {
            AStarPlanner.Cell cell = new AStarPlanner.Cell(in.readInt(), in.readInt());
            double dx = in.readDouble(), dy = in.readDouble();
            int width = in.readInt(), height = in.readInt();
            int left = in.readInt(), top = in.readInt(), stride = in.readInt();
            long pixels = (long) width * height;
            if (width < 16 || height < 16 || pixels > 1_000_000 || left < 0 || top < 0
                    || stride < 1 || !Double.isFinite(dx) || !Double.isFinite(dy)
                    || Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5)
                throw new java.io.IOException("Invalid saved landmark");
            pixelBudget -= pixels;
            if (pixelBudget < 0) throw new java.io.IOException("Saved landmarks exceed capture budget");
            byte[] image = new byte[(int) pixels];
            in.readFully(image);
            landmarks.put(cell, new Landmark(new MinimapRegion.Crop(
                    image, width, height, left, top, stride), dx, dy));
        }
        position.requireLandmark();
    }

    public synchronized void invalidatePosition() {
        awaitingClearFrame = false;
        position.invalidate();
        positionFresh = false;
        latestCrop = null;
    }
    public synchronized void resetPosition() {
        interruptCapture();
        position.reset();
        mapBuilder.clear();
        landmarks.clear();
        rehearsal.reset();
    }
    public synchronized boolean hasFreshPosition() { return positionFresh; }
    public synchronized int playerX() { return position.x(); }
    public synchronized int playerY() { return position.y(); }
    public GridMap map() { return mapBuilder.map(); }
    public MinimapMapBuilder mapBuilder() { return mapBuilder; }

    public static final class Update {
        public final boolean accepted;
        public final int playerX, playerY;
        public final double confidence;
        public final MinimapMotionEstimator.Estimate motion;
        public final String message;
        private Update(boolean accepted, int playerX, int playerY, double confidence,
                       MinimapMotionEstimator.Estimate motion, String message) {
            this.accepted = accepted;
            this.playerX = playerX;
            this.playerY = playerY;
            this.confidence = confidence;
            this.motion = motion;
            this.message = message;
        }
    }
}
