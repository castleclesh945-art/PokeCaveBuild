package com.bielhazzard.mobile.nav;

import java.util.Arrays;
import java.util.HashMap;
import java.util.Map;

/** Grid model. Permanent terrain and temporary occupancy are kept separately. */
public final class GridMap {
    public static final int UNKNOWN = -1, FREE = 0, WALL = 1;
    private final int width, height;
    private final byte[] terrain;
    private final Map<Integer, Long> temporaryBlocks = new HashMap<>();

    public GridMap(int width, int height) {
        if (width <= 0 || height <= 0 || (long) width * height > 1_000_000L)
            throw new IllegalArgumentException("Invalid map dimensions");
        this.width = width;
        this.height = height;
        this.terrain = new byte[width * height];
        // Unknown is the safe default: unseen cells must never be treated as traversable.
        Arrays.fill(this.terrain, (byte) UNKNOWN);
    }
    void clear() {
        Arrays.fill(terrain, (byte) UNKNOWN);
        temporaryBlocks.clear();
    }

    public int width() { return width; }
    public int height() { return height; }
    public boolean contains(int x, int y) { return x >= 0 && y >= 0 && x < width && y < height; }
    public int terrain(int x, int y) { return contains(x,y) ? terrain[index(x,y)] : WALL; }
    public void setTerrain(int x, int y, int value) {
        if (!contains(x,y) || (value != UNKNOWN && value != FREE && value != WALL))
            throw new IllegalArgumentException("Invalid terrain cell");
        terrain[index(x,y)] = (byte)value;
    }
    /** A dynamic obstacle expires at expiresAtMillis; it never changes permanent terrain. */
    public void blockTemporarily(int x, int y, long expiresAtMillis) {
        if (!contains(x,y) || expiresAtMillis < 0) throw new IllegalArgumentException("Invalid temporary obstacle");
        temporaryBlocks.merge(index(x,y), expiresAtMillis, Math::max);
    }
    public void clearTemporary(int x, int y) {
        if (contains(x,y)) temporaryBlocks.remove(index(x,y));
    }
    public boolean isWalkable(int x, int y, long nowMillis) {
        return canEnter(x, y, nowMillis, false);
    }

    boolean canEnter(int x, int y, long nowMillis, boolean allowUnknown) {
        if (!contains(x,y) || (terrain(x,y) != FREE
                && !(allowUnknown && terrain(x,y) == UNKNOWN))) return false;
        Integer key = index(x,y);
        Long expiry = temporaryBlocks.get(key);
        if (expiry == null) return true;
        if (expiry <= nowMillis) { temporaryBlocks.remove(key); return true; }
        return false;
    }
    public boolean isPermanentWall(int x, int y) { return terrain(x,y) == WALL; }
    private int index(int x, int y) { return y * width + x; }
}
