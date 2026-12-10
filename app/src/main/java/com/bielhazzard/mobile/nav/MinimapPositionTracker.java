package com.bielhazzard.mobile.nav;

/**
 * Dead-reckoning position accumulator driven by calibrated minimap scroll.
 * Coordinates are relative to the point where tracking starts, not world
 * coordinates. Invalid, stale, low-confidence, or implausibly large samples
 * are rejected without changing the last known position.
 */
public final class MinimapPositionTracker {
    private final MinimapScaleCalibration calibration;
    private double playerPixelX, playerPixelY;
    private int sqmX, sqmY;
    private long lastTimestampNanos;

    public MinimapPositionTracker(MinimapScaleCalibration calibration) {
        if (calibration == null) throw new IllegalArgumentException("calibration");
        this.calibration = calibration;
    }

    public boolean update(int mapDxPixels, int mapDyPixels, double confidence,
                          int matchedBlocks, long timestampNanos) {
        if (!calibration.isReady() || !Double.isFinite(confidence) || confidence < 0.70 || confidence > 1.0 || matchedBlocks < 3
                || timestampNanos <= lastTimestampNanos
                || mapDxPixels < -80 || mapDxPixels > 80
                || mapDyPixels < -80 || mapDyPixels > 80) {
            return false;
        }
        // A long gap breaks continuity: discard this displacement, but advance
        // the time baseline so the next consecutive pair can reacquire tracking.
        // Keeping the old timestamp would reject every later frame forever.
        if (lastTimestampNanos != 0
                && timestampNanos - lastTimestampNanos > 2_000_000_000L) {
            lastTimestampNanos = timestampNanos;
            return false;
        }
        double nextX = playerPixelX - mapDxPixels;
        double nextY = playerPixelY - mapDyPixels;
        int nextSqmX = (int)Math.round(nextX / calibration.pixelsPerSqmX());
        int nextSqmY = (int)Math.round(nextY / calibration.pixelsPerSqmY());
        if (Math.abs(nextSqmX - sqmX) > 12 || Math.abs(nextSqmY - sqmY) > 12) return false;
        playerPixelX = nextX;
        playerPixelY = nextY;
        sqmX = nextSqmX;
        sqmY = nextSqmY;
        lastTimestampNanos = timestampNanos;
        return true;
    }

    public int x() { return sqmX; }
    public int y() { return sqmY; }
    public long lastTimestampNanos() { return lastTimestampNanos; }

    public void reset() {
        playerPixelX = playerPixelY = 0;
        sqmX = sqmY = 0;
        lastTimestampNanos = 0;
    }
}
