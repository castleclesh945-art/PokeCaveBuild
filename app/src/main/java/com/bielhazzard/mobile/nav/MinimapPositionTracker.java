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
    private boolean continuityLost;

    public MinimapPositionTracker(MinimapScaleCalibration calibration) {
        if (calibration == null) throw new IllegalArgumentException("calibration");
        this.calibration = calibration;
    }

    public boolean update(int mapDxPixels, int mapDyPixels, double confidence,
                          int matchedBlocks, long timestampNanos) {
        if (continuityLost || !calibration.isReady() || !Double.isFinite(confidence) || confidence < 0.70 || confidence > 1.0 || matchedBlocks < 3
                || timestampNanos <= lastTimestampNanos
                || mapDxPixels < -80 || mapDxPixels > 80
                || mapDyPixels < -80 || mapDyPixels > 80) {
            invalidate();
            return false;
        }
        // Consecutive frame matches cannot recover displacement missed during a gap.
        if (lastTimestampNanos != 0
                && timestampNanos - lastTimestampNanos > 2_000_000_000L) {
            invalidate();
            return false;
        }
        double nextX = playerPixelX - mapDxPixels;
        double nextY = playerPixelY - mapDyPixels;
        int nextSqmX = (int)Math.round(nextX / calibration.pixelsPerSqmX());
        int nextSqmY = (int)Math.round(nextY / calibration.pixelsPerSqmY());
        if (Math.abs((long) nextSqmX - sqmX) > 12 || Math.abs((long) nextSqmY - sqmY) > 12) {
            invalidate();
            return false;
        }
        playerPixelX = nextX;
        playerPixelY = nextY;
        sqmX = nextSqmX;
        sqmY = nextSqmY;
        lastTimestampNanos = timestampNanos;
        return true;
    }

    boolean reanchor(int x, int y, double offsetX, double offsetY, long timestampNanos) {
        if (!continuityLost || !calibration.isReady() || timestampNanos <= lastTimestampNanos) return false;
        playerPixelX = (x + offsetX) * calibration.pixelsPerSqmX();
        playerPixelY = (y + offsetY) * calibration.pixelsPerSqmY();
        sqmX = x;
        sqmY = y;
        lastTimestampNanos = timestampNanos;
        continuityLost = false;
        return true;
    }

    double cellOffsetX() { return playerPixelX / calibration.pixelsPerSqmX() - sqmX; }
    double cellOffsetY() { return playerPixelY / calibration.pixelsPerSqmY() - sqmY; }

    public int x() { return sqmX; }
    public int y() { return sqmY; }
    public long lastTimestampNanos() { return lastTimestampNanos; }

    public void invalidate() {
        if (lastTimestampNanos != 0) continuityLost = true;
    }

    void requireLandmark() { continuityLost = true; }

    public void reset() {
        continuityLost = false;
        playerPixelX = playerPixelY = 0;
        sqmX = sqmY = 0;
        lastTimestampNanos = 0;
    }
}
