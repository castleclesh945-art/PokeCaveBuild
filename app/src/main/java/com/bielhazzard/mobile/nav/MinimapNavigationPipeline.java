package com.bielhazzard.mobile.nav;

/**
 * Joins minimap artwork motion, calibrated relative position, and conservative
 * terrain observations. This is a reusable core pipeline; screen-capture
 * wiring and a validated visual terrain classifier are separate requirements.
 */
public final class MinimapNavigationPipeline {
    private final MinimapPositionTracker position;
    private final MinimapMapBuilder mapBuilder;
    private boolean positionFresh;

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
        return new Update(true, position.x(), position.y(), motion.confidence,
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

    public synchronized void invalidatePosition() {
        position.invalidate();
        positionFresh = false;
    }
    public synchronized void resetPosition() {
        position.reset();
        mapBuilder.clear();
        positionFresh = false;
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
