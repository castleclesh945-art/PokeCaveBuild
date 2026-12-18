package com.bielhazzard.mobile.nav;

import java.util.Arrays;
import java.util.Random;

public final class VisualHuntTest {
    private static final int W = 180, H = 172, STRIDE = 310;
    private static final int X = 74, Y = 79;

    private static byte[] crop(byte[] world, int left, int top, int mx, int my) {
        byte[] frame = new byte[W * H];
        for (int y = 0; y < H; y++)
            System.arraycopy(world, (top + y) * STRIDE + left, frame, y * W, W);
        for (int i = -4; i <= 4; i++) {
            frame[my * W + mx + i] = (byte) 250;
            frame[(my + i) * W + mx] = (byte) 250;
        }
        return frame;
    }

    private static void at(int[] actual, int x, int y) {
        if (!Arrays.equals(actual, new int[]{x, y}))
            throw new AssertionError("Expected " + x + "," + y + " but was " + Arrays.toString(actual));
    }

    public static void main(String[] args) {
        byte[] world = new byte[STRIDE * 340];
        Random random = new Random(42);
        for (int i = 0; i < world.length; i++) world[i] = (byte) random.nextInt(210);
        byte[] original = crop(world, 25, 30, X, Y);
        long[][] reference = VisualHunt.reference(original, W, H, X, Y);
        int mask = VisualHunt.markerMask(original, W, X, Y);
        if (!Arrays.equals(VisualHunt.detectMarker(original, W, H), new int[]{X, Y, mask}))
            throw new AssertionError("Could not find the unique cross without a tap.");
        byte[] ambiguous = original.clone();
        for (int d = -4; d <= 4; d++) {
            ambiguous[48 * W + 110 + d] = (byte) 250;
            ambiguous[(48 + d) * W + 110] = (byte) 250;
        }
        if (VisualHunt.detectMarker(ambiguous, W, H) != null)
            throw new AssertionError("Two crosses must ask for a manual selection.");
        for (int dx = -4; dx <= 4; dx++) for (int dy = -4; dy <= 4; dy++) {
            int[] snapped = VisualHunt.snapMarker(original, W, H, X + dx, Y + dy);
            if (!Arrays.equals(snapped, new int[]{X, Y, mask}))
                throw new AssertionError("Imprecise cross tap was not recovered: " + dx + "," + dy);
        }
        int[][] destinations = {{122, 80}, {142, 139}, {58, 57}};
        for (int[] point : destinations) {
            int px = point[0], py = point[1];
            byte[] scrolled = crop(world, 53, 47, X, Y);
            at(VisualHunt.locate(scrolled, W, H, reference, px, py, new int[]{X, Y}), px - 28, py - 17);
            byte[] arrived = crop(world, 25, 30, px, py);
            int[] live = VisualHunt.findMarker(arrived, W, H, mask, X, Y);
            at(live, px, py);
            at(VisualHunt.locate(arrived, W, H, reference, px, py, live), px, py);
        }
        byte[] empty = new byte[W * H];
        if (VisualHunt.locate(empty, W, H, reference, X, Y, null) != null ||
                VisualHunt.findMarker(empty, W, H, mask, X, Y) != null)
            throw new AssertionError("A blank minimap must not produce a destination or a position.");
        System.out.println("Visual Hunt: 3 destinos, mapa deslocado, cruz móvel e mapa vazio.");
    }
}
