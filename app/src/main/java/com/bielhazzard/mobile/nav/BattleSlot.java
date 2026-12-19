package com.bielhazzard.mobile.nav;

/** Confirms occupancy of a user-selected battle row against its empty appearance. */
public final class BattleSlot {
    private final byte[] empty;
    private int frames, emptyFrames;
    private boolean targeted;

    public BattleSlot(byte[] empty) { this.empty = empty.clone(); }

    public void observe(byte[] frame) {
        int changed = 0, samples = 0, brightest = 0;
        for (int i = 0; i < empty.length; i += 3) {
            int value = frame[i] & 255;
            brightest = Math.max(brightest, value);
            if (Math.abs(value - (empty[i] & 255)) >= 26) changed++;
            samples++;
        }
        if (brightest <= 5) { missing(); return; }
        if (changed * 100 >= samples * 12) {
            frames = Math.min(3, frames + 1);
            emptyFrames = 0;
        } else {
            frames = 0;
            if (++emptyFrames >= 2) targeted = false;
        }
    }

    public void missing() { frames = 0; emptyFrames = 0; }
    public boolean shouldTarget() { return frames >= 3 && !targeted; }
    public void targeted() { targeted = true; }
}
