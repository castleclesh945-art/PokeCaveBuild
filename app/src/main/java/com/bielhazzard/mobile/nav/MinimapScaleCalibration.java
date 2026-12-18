package com.bielhazzard.mobile.nav;

/**
 * Converts minimap artwork displacement to player SQMs only after a controlled
 * in-game calibration. Map scroll is opposite to player travel.
 */
public final class MinimapScaleCalibration {
    private double pixelsPerSqmX;
    private double pixelsPerSqmY;

    public boolean addSample(int mapDxPixels, int mapDyPixels,
                             int playerSqmDx, int playerSqmDy,
                             double confidence, int matchedBlocks) {
        if (!Double.isFinite(confidence) || confidence < 0.70 || confidence > 1.0 || matchedBlocks < 3
                || (playerSqmDx == 0 && playerSqmDy == 0)) return false;
        // Validate the complete sample before mutating either axis. A rejected
        // vertical component must never leave a partially applied horizontal scale.
        double scaleX = 0.0, scaleY = 0.0;
        if (playerSqmDx != 0) {
            scaleX = Math.abs(mapDxPixels / (double) playerSqmDx);
            if (!validSample(mapDxPixels, playerSqmDx, scaleX, pixelsPerSqmX)) return false;
        } else if (mapDxPixels < -2 || mapDxPixels > 2) return false;
        if (playerSqmDy != 0) {
            scaleY = Math.abs(mapDyPixels / (double) playerSqmDy);
            if (!validSample(mapDyPixels, playerSqmDy, scaleY, pixelsPerSqmY)) return false;
        } else if (mapDyPixels < -2 || mapDyPixels > 2) return false;

        if (playerSqmDx != 0)
            pixelsPerSqmX = pixelsPerSqmX == 0 ? scaleX : blend(pixelsPerSqmX, scaleX);
        if (playerSqmDy != 0)
            pixelsPerSqmY = pixelsPerSqmY == 0 ? scaleY : blend(pixelsPerSqmY, scaleY);
        return true;
    }

    private static boolean validSample(int scroll, int step, double scale, double previous) {
        return (long) scroll * step < 0 && scale >= 0.5 && scale <= 40.0
                && (previous == 0 || Math.abs(previous - scale) / previous <= 0.35);
    }

    private static double blend(double oldValue, double sample) {
        return oldValue * 0.75 + sample * 0.25;
    }

    boolean restoreScale(double x, double y) {
        if (!Double.isFinite(x) || !Double.isFinite(y) || x < 0.5 || y < 0.5
                || x > 40 || y > 40) return false;
        pixelsPerSqmX = x;
        pixelsPerSqmY = y;
        return true;
    }

    void reset() {
        pixelsPerSqmX = 0;
        pixelsPerSqmY = 0;
    }

    public boolean isReady() { return pixelsPerSqmX > 0 && pixelsPerSqmY > 0; }
    public double pixelsPerSqmX() { return pixelsPerSqmX; }
    public double pixelsPerSqmY() { return pixelsPerSqmY; }

    /** Returns null until both axes have been calibrated and the estimate is reliable. */
    public int[] toPlayerSqm(int mapDxPixels, int mapDyPixels,
                             double confidence, int matchedBlocks) {
        if (!isReady() || !Double.isFinite(confidence) || confidence < 0.70 || confidence > 1.0 || matchedBlocks < 3) return null;
        int dx = (int) Math.round(-mapDxPixels / pixelsPerSqmX);
        int dy = (int) Math.round(-mapDyPixels / pixelsPerSqmY);
        return new int[] { dx, dy };
    }
}
