package com.bielhazzard.mobile.nav;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * Joins minimap artwork motion, calibrated relative position, and conservative
 * terrain observations. This is a reusable core pipeline; screen-capture
 * wiring and a validated visual terrain classifier are separate requirements.
 */
public final class MinimapNavigationPipeline {
    private final MinimapPositionTracker position;
    private final MinimapMapBuilder mapBuilder;
    private static final int MAX_LANDMARKS = 32;
    private static final double MAX_LANDMARK_ERROR = 5.0;
    private final Map<AStarPlanner.Cell, MinimapRegion.Crop> landmarks = new LinkedHashMap<>();
    private boolean positionFresh;
    private MinimapRegion.Crop latestCrop;
    private double confidence;
    private AStarPlanner.Cell pendingLandmark;
    private long pendingLandmarkTime;

    public MinimapNavigationPipeline(MinimapScaleCalibration calibration,
                                     int mapWidth, int mapHeight) {
        if (calibration == null) throw new IllegalArgumentException("calibration");
        this.position = new MinimapPositionTracker(calibration);
        this.mapBuilder = new MinimapMapBuilder(
                mapWidth, mapHeight, mapWidth / 2, mapHeight / 2);
    }

    /** Processes two consecutive minimap crops. Invalid samples disable tile observation. */
    public synchronized Update update(MinimapRegion.Crop previous,
                                      MinimapRegion.Crop current,
                                      long timestampNanos) {
        MinimapMotionEstimator.Estimate motion =
                MinimapMotionEstimator.estimate(previous, current);
        if (!motion.valid || !position.update(motion.mapDxPixels,
                motion.mapDyPixels, motion.confidence,
                motion.matchedBlocks, timestampNanos)) {
            invalidatePosition();
            return new Update(false, position.x(), position.y(),
                    motion.valid ? motion.confidence : 0.0,
                    "Posição sem referência confiável.");
        }
        positionFresh = true;
        latestCrop = current;
        confidence = motion.confidence;
        return new Update(true, position.x(), position.y(), confidence,
                "Posição relativa atualizada.");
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

    /** Call only after independent confirmation of the position and minimap geometry. */
    public synchronized boolean rememberVerifiedLandmark(int x, int y) {
        if (!positionFresh || latestCrop == null || confidence < NavigationEngine.MIN_CONFIDENCE
                || position.x() != x || position.y() != y) return false;
        AStarPlanner.Cell cell = new AStarPlanner.Cell(x, y);
        if (!landmarks.containsKey(cell) && landmarks.size() == MAX_LANDMARKS) {
            landmarks.remove(landmarks.keySet().iterator().next());
        }
        landmarks.put(cell, latestCrop.snapshot());
        return true;
    }

    /** Restores a known cell only when precisely one verified landmark matches. */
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
        for (Map.Entry<AStarPlanner.Cell, MinimapRegion.Crop> landmark : landmarks.entrySet()) {
            MinimapMotionEstimator.Estimate estimate = MinimapMotionEstimator.estimate(landmark.getValue(), current);
            if (!estimate.valid || estimate.mapDxPixels != 0 || estimate.mapDyPixels != 0
                    || estimate.confidence < NavigationEngine.MIN_CONFIDENCE
                    || estimate.meanError > MAX_LANDMARK_ERROR) continue;
            if (match != null) {
                pendingLandmark = null;
                pendingLandmarkTime = timestampNanos;
                return false;
            }
            match = landmark.getKey();
            matchConfidence = estimate.confidence;
        }
        boolean confirmed = match != null && match.equals(pendingLandmark)
                && timestampNanos - pendingLandmarkTime <= 1_500_000_000L;
        pendingLandmark = match;
        pendingLandmarkTime = timestampNanos;
        if (!confirmed || !position.reanchor(match.x, match.y, timestampNanos)) return false;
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

    public synchronized void invalidatePosition() {
        position.invalidate();
        positionFresh = false;
        latestCrop = null;
    }
    public synchronized void resetPosition() {
        position.reset();
        mapBuilder.clear();
        landmarks.clear();
        pendingLandmark = null;
        pendingLandmarkTime = 0;
        positionFresh = false;
        latestCrop = null;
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
        public final String message;
        private Update(boolean accepted, int playerX, int playerY,
                       double confidence, String message) {
            this.accepted = accepted;
            this.playerX = playerX;
            this.playerY = playerY;
            this.confidence = confidence;
            this.message = message;
        }
    }
}
