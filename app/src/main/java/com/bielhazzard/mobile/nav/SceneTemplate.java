package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.List;

/** Locate a calibrated visual detail without depending on overall brightness. */
public final class SceneTemplate {
    private final int width, height;
    private final int[] xs = new int[36], ys = new int[36], samples = new int[36];
    private final int sum, variance;

    public SceneTemplate(byte[] pixels, int width, int x, int y, int w, int h) {
        this.width = w;
        this.height = h;
        int total = 0, squares = 0;
        for (int i = 0; i < samples.length; i++) {
            xs[i] = (i % 6 + 1) * w / 7;
            ys[i] = (i / 6 + 1) * h / 7;
            int value = pixels[(y + ys[i]) * width + x + xs[i]] & 255;
            samples[i] = value;
            total += value;
            squares += value * value;
        }
        sum = total;
        variance = squares * samples.length - sum * sum;
        if (variance < samples.length * samples.length * 64)
            throw new IllegalArgumentException("Escolha um detalhe com mais contraste.");
    }

    public List<int[]> locate(byte[] pixels, int stride, int rows, int limit) {
        List<int[]> points = new ArrayList<>();
        for (int y = 0; y <= rows - height; y += 2) {
            for (int x = 0; x <= stride - width; x += 2) {
                int total = 0, squares = 0, products = 0;
                for (int i = 0; i < samples.length; i++) {
                    int value = pixels[(y + ys[i]) * stride + x + xs[i]] & 255;
                    total += value;
                    squares += value * value;
                    products += samples[i] * value;
                }
                int covariance = products * samples.length - sum * total;
                int spread = squares * samples.length - total * total;
                if (spread <= 0 || covariance <= 0 ||
                        (double) covariance * covariance < .82 * variance * spread) continue;
                int px = x + width / 2, py = y + height / 2;
                boolean overlaps = false;
                for (int[] point : points) {
                    if (Math.abs(point[0] - px) < width && Math.abs(point[1] - py) < height) {
                        overlaps = true;
                        break;
                    }
                }
                if (!overlaps) points.add(new int[]{px, py});
                if (points.size() >= limit) return points;
            }
        }
        return points;
    }
}
