package com.bielhazzard.mobile.nav;

/** Confirms that a local part of the calibrated empty Battle area changed. */
public final class BattleSlot {
    private final byte[] empty;
    private final int width;
    private int changedFrames, emptyFrames;
    private boolean occupied;

    public BattleSlot(byte[] empty, int width) {
        this.empty = empty.clone();
        this.width = width;
    }

    public void observe(byte[] frame) {
        if (frame.length != empty.length) { missing(); return; }
        boolean lit = false;
        for (byte pixel : frame) if ((pixel & 255) > 5) { lit = true; break; }
        if (!lit) { missing(); return; }
        boolean changed = false;
        int height = frame.length / width;
        for (int y = 0; y + 8 <= height && !changed; y += 4) {
            for (int x = 0; x + 8 <= width && !changed; x += 4) {
                int count = 0;
                for (int row = 0; row < 8; row++) for (int col = 0; col < 8; col++) {
                    int i = (y + row) * width + x + col;
                    if (Math.abs((frame[i] & 255) - (empty[i] & 255)) >= 26) count++;
                }
                changed = count >= 29;
            }
        }
        if (changed) {
            emptyFrames = 0;
            if (++changedFrames >= 2) occupied = true;
        } else {
            changedFrames = 0;
            if (++emptyFrames >= 2) occupied = false;
        }
    }

    public void missing() { changedFrames = emptyFrames = 0; occupied = false; }
    public boolean occupied() { return occupied; }
}
