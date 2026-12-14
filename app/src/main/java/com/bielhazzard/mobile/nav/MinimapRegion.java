package com.bielhazzard.mobile.nav;

/**
 * Extracts the interior of the top-right minimap observed in PokeXJunior.
 * The bezel is cropped away and the fixed center marker is neutralized so
 * block matching focuses more on the scrolling map artwork.
 *
 * This is calibrated only to the supplied landscape layout; other layouts
 * must be detected/validated before they can be used for navigation.
 */
public final class MinimapRegion {
    private static final float LEFT_FRACTION = 0.86f;
    private static final float TOP_FRACTION = 0.0f;
    private static final float RIGHT_FRACTION = 1.0f;
    private static final float BOTTOM_FRACTION = 0.315f;
    private static final float INNER_MARGIN = 0.06f;
    private static final float CENTER_MASK = 0.24f;
    private static final int TEXTURE_BLOCK = 8;
    private static final int MIN_TEXTURED_BLOCKS = 3;

    private MinimapRegion() { }

    @FunctionalInterface
    public interface PixelReader {
        int grayscaleAt(int x, int y);
    }

    public static Crop isolate(byte[] grayscale, int width, int height) {
        if (grayscale == null || (long) width * height != grayscale.length) return null;
        return isolate(width, height, (x, y) -> grayscale[y * width + x] & 255);
    }

    public static Crop isolate(int width, int height, PixelReader reader) {
        if (width < 64 || height < 64 || width < height) return null;

        int contentLeft = 0;
        int contentRight = width;
        // Landscape capture may include side bars that shift the game's right edge.
        int maxBar = width / 10;
        while (contentLeft < maxBar && isBlackColumn(reader, contentLeft, height)) contentLeft++;
        while (width - contentRight < maxBar
                && isBlackColumn(reader, contentRight - 1, height)) contentRight--;
        if (contentLeft < width / 50 || contentLeft == maxBar) contentLeft = 0;
        if (width - contentRight < width / 50 || width - contentRight == maxBar) contentRight = width;
        int contentWidth = contentRight - contentLeft;
        int panelLeft = contentLeft + Math.round(contentWidth * LEFT_FRACTION);
        int panelTop = Math.round(height * TOP_FRACTION);
        int panelRight = contentLeft + Math.round(contentWidth * RIGHT_FRACTION);
        int panelBottom = Math.round(height * BOTTOM_FRACTION);
        if (panelLeft < 0 || panelTop < 0 || panelRight > width || panelBottom > height
                || panelRight <= panelLeft || panelBottom <= panelTop) return null;

        int panelWidth = panelRight - panelLeft, panelHeight = panelBottom - panelTop;
        int marginX = Math.round(panelWidth * INNER_MARGIN);
        int marginY = Math.round(panelHeight * INNER_MARGIN);
        int left = panelLeft + marginX, top = panelTop + marginY;
        int cropWidth = panelWidth - 2 * marginX, cropHeight = panelHeight - 2 * marginY;
        return readCrop(left, top, cropWidth, cropHeight, 1, reader);
    }

    private static boolean isBlackColumn(PixelReader reader, int column, int height) {
        for (int sample = 1; sample <= 12; sample++) {
            if (reader.grayscaleAt(column, sample * height / 13) != 0) return false;
        }
        return true;
    }

    public static Crop isolateScene(int width, int height, PixelReader reader) {
        if (width < 64 || height < 64 || width < height) return null;
        int stride = Math.max(1, (width + 299) / 300);
        return readCrop(Math.round(width * .22f), Math.round(height * .21f),
                Math.round(width * .55f) / stride, Math.round(height * .63f) / stride,
                stride, reader);
    }

    private static Crop readCrop(int left, int top, int cropWidth, int cropHeight,
                                 int stride, PixelReader reader) {
        if (cropWidth < 32 || cropHeight < 32) return null;

        byte[] pixels = new byte[cropWidth * cropHeight];
        for (int y = 0; y < cropHeight; y++) {
            for (int x = 0; x < cropWidth; x++) {
                int grayscale = reader.grayscaleAt(left + x * stride, top + y * stride);
                if (grayscale < 0 || grayscale > 255) return null;
                pixels[y * cropWidth + x] = (byte) grayscale;
            }
        }

        // The white cross/player marker is stationary at the center. A neutral
        // patch reduces its influence on matching the moving map beneath it.
        int maskW = Math.max(1, Math.round(cropWidth * CENTER_MASK));
        int maskH = Math.max(1, Math.round(cropHeight * CENTER_MASK));
        int maskLeft = (cropWidth - maskW) / 2, maskTop = (cropHeight - maskH) / 2;
        for (int y = maskTop; y < maskTop + maskH; y++) {
            for (int x = maskLeft; x < maskLeft + maskW; x++) {
                pixels[y * cropWidth + x] = 0;
            }
        }
        // A geometric crop alone is not evidence that the minimap is present.
        // Reject blank/flat UI regions so the overlay cannot report a false
        // minimap candidate when the game is loading, covered, or not visible.
        if (countTexturedBlocks(pixels, cropWidth, cropHeight) < MIN_TEXTURED_BLOCKS) return null;
        return new Crop(pixels, cropWidth, cropHeight, left, top, stride);
    }

    private static int countTexturedBlocks(byte[] pixels, int width, int height) {
        int textured = 0;
        for (int top = 0; top + TEXTURE_BLOCK <= height; top += TEXTURE_BLOCK) {
            for (int left = 0; left + TEXTURE_BLOCK <= width; left += TEXTURE_BLOCK) {
                int min = 255, max = 0;
                for (int y = 0; y < TEXTURE_BLOCK; y += 2) {
                    for (int x = 0; x < TEXTURE_BLOCK; x += 2) {
                        int value = pixels[(top + y) * width + left + x] & 255;
                        min = Math.min(min, value);
                        max = Math.max(max, value);
                    }
                }
                if (max - min >= 8) textured++;
            }
        }
        return textured;
    }

    public static final class Crop {
        public final byte[] grayscale;
        public final int width, height, left, top;
        final int stride;
        Crop snapshot() {
            return new Crop(grayscale.clone(), width, height, left, top, stride);
        }
        private Crop(byte[] grayscale, int width, int height, int left, int top, int stride) {
            this.grayscale = grayscale; this.width = width; this.height = height;
            this.left = left; this.top = top;
            this.stride = stride;
        }
    }
}
