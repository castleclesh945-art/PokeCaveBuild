package com.bielhazzard.mobile.nav;

/** A waypoint allows a second tap only if its relative offset never changed. */
public final class DestinationProgress {
    private int taps, stableArrivals, tapX, tapY;
    private long retryAt;
    private boolean stationary;

    public void observe(int dx, int dy) {
        if (taps > 0 && (dx != tapX || dy != tapY)) stationary = false;
        stableArrivals = taps > 0 && distance(dx, dy) <= 2 ? stableArrivals + 1 : 0;
    }

    public void missing() {
        stableArrivals = 0;
        stationary = false;
    }

    public boolean arrived() { return stableArrivals >= 3; }
    public boolean tapped() { return taps != 0; }

    public boolean canTap(long now, int dx, int dy) {
        return taps == 0 || (taps == 1 && stationary && now >= retryAt && distance(dx, dy) > 2);
    }

    public void sent(long now, int dx, int dy) {
        if (taps == 0) {
            tapX = dx;
            tapY = dy;
            stationary = true;
            retryAt = now + 800;
        }
        taps++;
    }

    private static int distance(int dx, int dy) {
        return Math.max(Math.abs(dx), Math.abs(dy));
    }
}
