package com.bielhazzard.mobile.nav;

import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Arrays;
import java.util.List;
import java.util.Locale;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import javax.imageio.ImageIO;

/** Runs the Android visual reader on ordered PNG frames without dispatching gestures. */
public final class SceneReplay {
    public static void main(String[] args) throws IOException {
        if (args.length != 1) throw new IllegalArgumentException("Expected a directory of PNG frames");
        List<Path> frames;
        try (Stream<Path> files = Files.list(Paths.get(args[0]))) {
            frames = files.filter(path -> path.getFileName().toString().endsWith(".png"))
                    .sorted().collect(Collectors.toList());
        }
        if (frames.size() < 2) throw new IllegalArgumentException("At least two frames are required");
        MinimapRegion.Crop previousScene = null, previousMinimap = null;
        System.out.println("frame,source,result,dx,dy,confidence,matched_regions");
        for (Path path : frames) {
            BufferedImage frame = ImageIO.read(path.toFile());
            if (frame == null) throw new IOException("Cannot read " + path);
            MinimapRegion.PixelReader pixel = (x, y) -> {
                int rgb = frame.getRGB(x, y);
                return (77 * ((rgb >> 16) & 255) + 150 * ((rgb >> 8) & 255) + 29 * (rgb & 255)) >> 8;
            };
            MinimapRegion.Crop scene = MinimapRegion.isolateScene(frame.getWidth(), frame.getHeight(), pixel);
            MinimapRegion.Crop minimap = MinimapRegion.isolate(frame.getWidth(), frame.getHeight(), pixel);
            report(path, "scene", previousScene, scene);
            report(path, "minimap", previousMinimap, minimap);
            previousScene = scene;
            previousMinimap = minimap;
        }
    }

    private static void report(Path frame, String source, MinimapRegion.Crop previous,
                               MinimapRegion.Crop current) {
        if (!MinimapMotionEstimator.sameGeometry(previous, current)) {
            System.out.printf("%s,%s,unavailable,,,,%n", frame.getFileName(), source);
            return;
        }
        boolean identical = Arrays.equals(previous.grayscale, current.grayscale);
        MinimapMotionEstimator.Estimate motion = MinimapMotionEstimator.estimate(previous, current);
        if (!motion.valid) {
            System.out.printf("%s,%s,%s,,,,%n", frame.getFileName(), source,
                    identical ? "identical_unmatched" : "changed_unmatched");
        } else {
            System.out.printf(Locale.ROOT, "%s,%s,%s,%d,%d,%.3f,%d%n", frame.getFileName(),
                    source, identical ? "identical" : "changed", motion.mapDxPixels,
                    motion.mapDyPixels, motion.confidence, motion.matchedBlocks);
        }
    }
}
