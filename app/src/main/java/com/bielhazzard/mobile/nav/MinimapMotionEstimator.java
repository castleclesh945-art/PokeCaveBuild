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
        if (previous.stride > 1) return estimateScene(previous, current);
        try {
            // BlockMotionEstimator searches current at (x + dx, y + dy) for
            // previous content, which is the artwork's actual scroll direction.
            boolean largeCrop = Math.min(previous.width, previous.height) >= 160;
            BlockMotionEstimator.Estimate match = BlockMotionEstimator.estimate(
                    previous.grayscale, current.grayscale,
                    previous.width, previous.height, largeCrop ? 12 : 8, largeCrop ? 8 : 4);
            if (!match.valid) {
                // A capture can skip intermediate frames, especially during a
                // directional calibration gesture. Search farther only on a miss.
                match = BlockMotionEstimator.estimate(previous.grayscale, current.grayscale,
                        previous.width, previous.height, 12, largeCrop ? 16 : 8);
                if (!match.valid) return Estimate.invalid();
            }
            return new Estimate(true, match.dx, match.dy,
                    match.confidence, match.meanError, match.matchedBlocks);
        } catch (IllegalArgumentException invalidCrop) {
            return Estimate.invalid();
        }
    }

    /**
     * Scene mode uses the same independent-region agreement principle as the
     * desktop reader. Larger patches give unique terrain features a vote even
     * when most individual floor tiles are identical.
     */
    private static Estimate estimateScene(MinimapRegion.Crop before, MinimapRegion.Crop after) {
        final int radius = 16, halfWidth = 12, halfHeight = 8;
        int width = before.width, height = before.height;
        int horizontalRoom = width - 2 * (radius + halfWidth) - 1;
        int verticalRoom = height - 2 * (radius + halfHeight) - 1;
        if (horizontalRoom < 24 || verticalRoom < 12) return Estimate.invalid();
        int[] dxs = new int[6], dys = new int[6], columns = new int[6], rows = new int[6];
        double[] errors = new double[6];
        int votes = 0;
        int diameter = 2 * radius + 1;
        double[] costs = new double[diameter * diameter];
        int count = (halfWidth + 1) * (halfHeight + 1);

        for (int row = 0; row < 2; row++) {
            for (int column = 0; column < 3; column++) {
                int cx = radius + halfWidth + column * horizontalRoom / 2;
                int cy = radius + halfHeight + row * verticalRoom;
                double best = Double.POSITIVE_INFINITY;
                int bestX = 0, bestY = 0;
                for (int dy = -radius; dy <= radius; dy++) {
                    for (int dx = -radius; dx <= radius; dx++) {
                        int error = 0;
                        for (int y = cy - halfHeight; y <= cy + halfHeight; y += 2) {
                            for (int x = cx - halfWidth; x <= cx + halfWidth; x += 2) {
                                int a = before.grayscale[y * width + x] & 255;
                                int b = after.grayscale[(y + dy) * width + x + dx] & 255;
                                error += Math.abs(a - b);
                            }
                        }
                        double score = error / (double) count;
                        costs[(dy + radius) * diameter + dx + radius] = score;
                        if (score < best) {
                            best = score;
                            bestX = dx;
                            bestY = dy;
                        }
                    }
                }
                if (best > 20 || Math.abs(bestX) == radius || Math.abs(bestY) == radius) continue;
                double alternative = Double.POSITIVE_INFINITY;
                for (int dy = -radius; dy <= radius; dy++) {
                    for (int dx = -radius; dx <= radius; dx++) {
                        if (Math.abs(dx - bestX) <= 1 && Math.abs(dy - bestY) <= 1) continue;
                        alternative = Math.min(alternative, costs[(dy + radius) * diameter + dx + radius]);
                    }
                }
                if (alternative - best < 2.5) continue;
                dxs[votes] = bestX;
                dys[votes] = bestY;
                columns[votes] = column;
                rows[votes] = row;
                errors[votes++] = best;
            }
        }

        int bestCount = 0, selected = 0;
        double selectedError = Double.POSITIVE_INFINITY;
        for (int i = 0; i < votes; i++) {
            int inliers = 0, columnMask = 0, rowMask = 0;
            double error = 0;
            for (int j = 0; j < votes; j++) {
                if (Math.abs(dxs[j] - dxs[i]) > 1 || Math.abs(dys[j] - dys[i]) > 1) continue;
                inliers++;
                columnMask |= 1 << columns[j];
                rowMask |= 1 << rows[j];
                error += errors[j];
            }
            if (rowMask != 3 || Integer.bitCount(columnMask) < 2) continue;
            if (inliers > bestCount || (inliers == bestCount && error < selectedError)) {
                bestCount = inliers;
                selected = i;
                selectedError = error;
            }
        }
        if (bestCount < 3 || bestCount * 4 < votes * 3) return Estimate.invalid();
        return new Estimate(true, dxs[selected], dys[selected], (double) bestCount / votes,
                selectedError / bestCount, bestCount);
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
