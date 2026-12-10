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

    private MinimapRegion() { }

    public static Crop isolate(byte[] grayscale, int width, int height) {
        if (grayscale == null || width < 64 || height < 64
                || (long) width * height != grayscale.length || width < height) return null;

        int panelLeft = Math.round(width * LEFT_FRACTION);
        int panelTop = Math.round(height * TOP_FRACTION);
        int panelRight = Math.round(width * RIGHT_FRACTION);
        int panelBottom = Math.round(height * BOTTOM_FRACTION);
        if (panelLeft < 0 || panelTop < 0 || panelRight > width || panelBottom > height
                || panelRight <= panelLeft || panelBottom <= panelTop) return null;

        int panelWidth = panelRight - panelLeft, panelHeight = panelBottom - panelTop;
        int marginX = Math.round(panelWidth * INNER_MARGIN);
        int marginY = Math.round(panelHeight * INNER_MARGIN);
        int left = panelLeft + marginX, top = panelTop + marginY;
        int cropWidth = panelWidth - 2 * marginX, cropHeight = panelHeight - 2 * marginY;
        if (cropWidth < 32 || cropHeight < 32) return null;

        byte[] pixels = new byte[cropWidth * cropHeight];
        for (int y = 0; y < cropHeight; y++) {
            System.arraycopy(grayscale, (top + y) * width + left,
                    pixels, y * cropWidth, cropWidth);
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
        return new Crop(pixels, cropWidth, cropHeight, left, top);
    }

    public static final class Crop {
        public final byte[] grayscale;
        public final int width, height, left, top;
        private Crop(byte[] grayscale, int width, int height, int left, int top) {
            this.grayscale = grayscale; this.width = width; this.height = height;
            this.left = left; this.top = top;
        }
    }
}
