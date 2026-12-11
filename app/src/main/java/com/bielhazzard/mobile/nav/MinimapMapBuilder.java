package com.bielhazzard.mobile.nav;

/**
 * Conservative accumulator for independently classified minimap tiles.
 * It deliberately does not infer terrain from grayscale pixels: callers must
 * supply a tile class from a validated classifier. Coordinates are relative
 * to the tracker origin and are translated into a bounded local grid.
 */
public final class MinimapMapBuilder {
    public static final double MIN_TERRAIN_CONFIDENCE = 0.90;
    private final GridMap map;
    private final int originX, originY;
    private int acceptedObservations;
    private int rejectedObservations;
    private int conflicts;

    public MinimapMapBuilder(int width, int height, int originX, int originY) {
        if (originX < 0 || originY < 0 || originX >= width || originY >= height)
            throw new IllegalArgumentException("Origin must be inside map");
        this.map = new GridMap(width, height);
        this.originX = originX;
        this.originY = originY;
    }

    /**
     * Records one explicit terrain classification. Unknown, weak-confidence,
     * and out-of-bounds observations never become walkable.
     */
    public synchronized boolean observe(int relativeX, int relativeY, int terrain,
                                         double confidence) {
        if ((terrain != GridMap.FREE && terrain != GridMap.WALL)
                || !Double.isFinite(confidence) || confidence < MIN_TERRAIN_CONFIDENCE || confidence > 1.0) {
            rejectedObservations++;
            return false;
        }
        int x = originX + relativeX;
        int y = originY + relativeY;
        if (!map.contains(x, y)) {
            rejectedObservations++;
            return false;
        }
        int previous = map.terrain(x, y);
        if (previous != GridMap.UNKNOWN && previous != terrain) {
            // Conflicting classifications invalidate the cell until a later
            // consistent observation is received; never guess which is right.
            map.setTerrain(x, y, GridMap.UNKNOWN);
            conflicts++;
            rejectedObservations++;
            return false;
        }
        map.setTerrain(x, y, terrain);
        acceptedObservations++;
        return true;
    }

    AStarPlanner.Cell cell(int relativeX, int relativeY) {
        return new AStarPlanner.Cell(originX + relativeX, originY + relativeY);
    }

    synchronized void clear() {
        map.clear();
        acceptedObservations = rejectedObservations = conflicts = 0;
    }

    public GridMap map() { return map; }
    public int acceptedObservations() { return acceptedObservations; }
    public int rejectedObservations() { return rejectedObservations; }
    public int conflicts() { return conflicts; }
}
