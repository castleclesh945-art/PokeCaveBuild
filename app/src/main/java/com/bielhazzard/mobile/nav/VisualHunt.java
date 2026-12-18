package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** Registers terrain pixels without a grid scale or accumulated player coordinates. */
public final class VisualHunt {
    private static final int[] DX = {-4, -2, 1, 4, -4, 0, 2, 4, -3, 3};
    private static final int[] DY = {-4, -3, -4, -2, 0, -1, 1, 3, 4, 4};

    private VisualHunt() {}

    private static long signature(byte[] image, int width, int x, int y) {
        long hash = 0;
        for (int i = 0; i < DX.length; i++)
            hash = (hash << 6) | ((image[(y + DY[i]) * width + x + DX[i]] & 255) >>> 2);
        return hash;
    }

    public static long[][] reference(byte[] image, int w, int h, int mx, int my) {
        List<long[]> patches = new ArrayList<>();
        int spacing = Math.max(9, Math.min(w, h) / 8);
        for (int y = 7; y < h - 7; y += spacing) for (int x = 7; x < w - 7; x += spacing) {
            if (Math.abs(x - mx) < 10 && Math.abs(y - my) < 10) continue;
            int low = 255, high = 0;
            for (int i = 0; i < DX.length; i++) {
                int brightness = image[(y + DY[i]) * w + x + DX[i]] & 255;
                low = Math.min(low, brightness);
                high = Math.max(high, brightness);
            }
            if (high - low >= 24) patches.add(new long[]{x, y, signature(image, w, x, y)});
        }
        return patches.toArray(new long[0][]);
    }

    public static int[] locate(byte[] image, int w, int h, long[][] patches,
                               int xTarget, int yTarget, int[] marker) {
        Map<Long, long[]> originals = new HashMap<>();
        boolean[] candidates = new boolean[8192];
        for (long[] patch : patches) {
            candidates[hashIndex(patch[2])] = true;
            long[] previous = originals.putIfAbsent(patch[2], patch);
            if (previous != null) originals.put(patch[2], new long[0]);
        }
        int[] votes = new int[(2 * w) * (2 * h)];
        int best = 0, winner = 0;
        for (int y = 4; y < h - 4; y++) for (int x = 4; x < w - 4; x++) {
            if (marker != null && Math.abs(x - marker[0]) < 9 && Math.abs(y - marker[1]) < 9) continue;
            long key = signature(image, w, x, y);
            if (!candidates[hashIndex(key)]) continue;
            long[] patch = originals.get(key);
            if (patch == null || patch.length == 0) continue;
            int index = (y - (int) patch[1] + h) * (2 * w) + x - (int) patch[0] + w;
            if (++votes[index] > best) {
                best = votes[index];
                winner = index;
            }
        }
        if (best < 3) return null;
        for (int i = 0; i < votes.length; i++)
            if (i != winner && votes[i] >= best - 1) return null;
        return new int[]{xTarget + winner % (2 * w) - w, yTarget + winner / (2 * w) - h};
    }

    private static int hashIndex(long key) {
        return (int) (key ^ (key >>> 13) ^ (key >>> 26) ^ (key >>> 39) ^ (key >>> 52)) & 8191;
    }

    public static int markerMask(byte[] image, int width, int x, int y) {
        int mask = 0;
        for (int dy = -2; dy <= 2; dy++) for (int dx = -2; dx <= 2; dx++)
            mask = (mask << 1) | ((image[(y + dy) * width + x + dx] & 255) >= 224 ? 1 : 0);
        return mask;
    }

    public static int[] snapMarker(byte[] image, int w, int h, int nearX, int nearY) {
        int best = Integer.MIN_VALUE;
        int[] match = null;
        for (int y = Math.max(3, nearY - 4); y <= Math.min(h - 4, nearY + 4); y++)
            for (int x = Math.max(3, nearX - 4); x <= Math.min(w - 4, nearX + 4); x++) {
                if ((image[y * w + x] & 255) < 224) continue;
                int mask = markerMask(image, w, x, y);
                int ink = Integer.bitCount(mask);
                if (ink < 3 || ink > 20) continue;
                // Prefer four continuous arms and a dark diagonal around the center.
                int arms = Integer.bitCount(mask & ((1 << 7) | (1 << 11) | (1 << 13) | (1 << 17)));
                int diagonals = Integer.bitCount(mask & ((1 << 6) | (1 << 8) | (1 << 16) | (1 << 18)));
                if (arms < 3) continue;
                int dx = x - nearX, dy = y - nearY;
                int score = 32 * arms - 12 * diagonals - dx * dx - dy * dy;
                if (score > best) { best = score; match = new int[]{x, y, mask}; }
                else if (score == best) match = null;
            }
        return match;
    }

    public static int[] detectMarker(byte[] image, int w, int h) {
        int[] match = null;
        int arms = (1 << 7) | (1 << 11) | (1 << 13) | (1 << 17);
        int diagonal = (1 << 6) | (1 << 8) | (1 << 16) | (1 << 18);
        int tips = (1 << 2) | (1 << 10) | (1 << 14) | (1 << 22);
        for (int y = 3; y < h - 3; y++) for (int x = 3; x < w - 3; x++) {
            if ((image[y * w + x] & 255) < 224) continue;
            int mask = markerMask(image, w, x, y);
            if ((mask & arms) != arms || Integer.bitCount(mask & diagonal) > 1 ||
                    Integer.bitCount(mask & tips) < 2 || Integer.bitCount(mask) > 13) continue;
            if (match != null) return null;
            match = new int[]{x, y, mask};
        }
        return match;
    }

    public static int[] findMarker(byte[] image, int w, int h, int mask, int x, int y) {
        if (mask == 0) return null;
        if (markerMask(image, w, x, y) == mask) return new int[]{x, y};
        int[] match = null;
        for (int row = 2; row < h - 2; row++) for (int col = 2; col < w - 2; col++) {
            if ((image[row * w + col] & 255) < 224 || markerMask(image, w, col, row) != mask) continue;
            if (match != null) return null;
            match = new int[]{col, row};
        }
        return match;
    }
}
