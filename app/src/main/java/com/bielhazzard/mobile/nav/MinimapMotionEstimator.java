package com.bielhazzard.mobile.nav;

/**
 * Estimates how map artwork moves inside the fixed minimap viewport.
 *
 * The player marker/cross is expected to remain near the viewport center while
 * the map scrolls underneath it. The returned dx/dy describe the observed
 * artwork displacement in minimap-crop pixels (not SQMs). A calibration step
 * and stable landmark validation are required before converting this to tiles.
 */
public final class MinimapMotionEstimator {
    private MinimapMotionEstimator() { }

    public static Estimate estimate(MinimapRegion.Crop previous,
                                     MinimapRegion.Crop current) {
        if (!sameGeometry(previous, current)) return Estimate.invalid();
        try {
            // BlockMotionEstimator searches current at (x + dx, y + dy) for
            // previous content, which is the artwork's actual scroll direction.
            boolean largeCrop = Math.min(previous.width, previous.height) >= 160;
            BlockMotionEstimator.Estimate match = BlockMotionEstimator.estimate(
                    previous.grayscale, current.grayscale,
                    previous.width, previous.height, largeCrop ? 12 : 8, previous.stride > 1 ? 16 : (largeCrop ? 8 : 4));
            if (!match.valid) return Estimate.invalid();
            return new Estimate(true, match.dx, match.dy,
                    match.confidence, match.meanError, match.matchedBlocks);
        } catch (IllegalArgumentException invalidCrop) {
            return Estimate.invalid();
        }
    }

    static boolean sameGeometry(MinimapRegion.Crop previous, MinimapRegion.Crop current) {
        return previous != null && current != null
                && previous.stride == current.stride
                && previous.left == current.left && previous.top == current.top
                && previous.width == current.width && previous.height == current.height;
    }

    public static final class Estimate {
        public final boolean valid;
        /** Observed map-artwork displacement in minimap pixels. */
        public final int mapDxPixels, mapDyPixels, matchedBlocks;
        public final double confidence, meanError;

        private Estimate(boolean valid, int dx, int dy, double confidence,
                         double meanError, int matchedBlocks) {
            this.valid = valid;
            this.mapDxPixels = dx;
            this.mapDyPixels = dy;
            this.confidence = confidence;
            this.meanError = meanError;
            this.matchedBlocks = matchedBlocks;
        }

        private static Estimate invalid() {
            return new Estimate(false, 0, 0, 0,
                    Double.POSITIVE_INFINITY, 0);
        }
    }
}
