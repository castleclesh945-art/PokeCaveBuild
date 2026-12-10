package com.bielhazzard.mobile.nav;

/**
 * Extracts a conservative candidate region for the top-right minimap layout
 * observed in the supplied PokeXJunior landscape screenshot.
 *
 * This is only a crop proposal. It does not recognize map tiles, the player
 * marker, coordinates, or obstacles, and must not be used to authorize movement.
 */
public final class MinimapRegion {
    private static final float LEFT_FRACTION = 0.86f;
    private static final float TOP_FRACTION = 0.0f;
    private static final float RIGHT_FRACTION = 1.0f;
    private static final float BOTTOM_FRACTION = 0.315f;

    private MinimapRegion() { }

    public static Crop isolate(byte[] grayscale, int width, int height) {
        if (grayscale == null || width < 64 || height < 64
                || (long) width * height != grayscale.length
                || width < height) return null;

        int left = Math.round(width * LEFT_FRACTION);
        int top = Math.round(height * TOP_FRACTION);
        int right = Math.round(width * RIGHT_FRACTION);
        int bottom = Math.round(height * BOTTOM_FRACTION);
        if (left < 0 || top < 0 || right > width || bottom > height
                || right <= left || bottom <= top) return null;

        int cropWidth = right - left;
        int cropHeight = bottom - top;
        byte[] pixels = new byte[cropWidth * cropHeight];
        for (int y = 0; y < cropHeight; y++) {
            System.arraycopy(grayscale, (top + y) * width + left,
                    pixels, y * cropWidth, cropWidth);
        }
        return new Crop(pixels, cropWidth, cropHeight, left, top);
    }

    public static final class Crop {
        public final byte[] grayscale;
        public final int width, height, left, top;

        private Crop(byte[] grayscale, int width, int height, int left, int top) {
            this.grayscale = grayscale;
            this.width = width;
            this.height = height;
            this.left = left;
            this.top = top;
        }
    }
}
