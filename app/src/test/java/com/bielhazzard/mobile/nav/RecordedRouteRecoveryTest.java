package com.bielhazzard.mobile.nav;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;

public final class RecordedRouteRecoveryTest {
    private static void expect(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    private static List<int[]> links(int... values) {
        List<int[]> result = new ArrayList<>();
        for (int i = 0; i < values.length; i += 4)
            result.add(new int[]{values[i], values[i+1], values[i+2], values[i+3]});
        return result;
    }
    public static void main(String[] args) {
        RecordedRouteRecovery.Cell start = new RecordedRouteRecovery.Cell(0, 0);
        List<int[]> graph = links(0,0,1,0, 1,0,2,0, 0,0,0,1, 0,1,0,2);
        List<RecordedRouteRecovery.Checkpoint> stands = Arrays.asList(
                new RecordedRouteRecovery.Checkpoint(3, 1, 0),
                new RecordedRouteRecovery.Checkpoint(7, 1, 0),
                new RecordedRouteRecovery.Checkpoint(11, 0, 2));
        RecordedRouteRecovery.Choice checkpoint = RecordedRouteRecovery.choose(
                new RecordedRouteRecovery.Cell(1, 0), stands, graph, 7, Collections.emptySet());
        expect(checkpoint != null && checkpoint.actionIndex == 7,
                "Crossing must select its correct action occurrence");
        checkpoint = RecordedRouteRecovery.choose(start, stands, graph, 6, Collections.emptySet());
        expect(checkpoint != null && checkpoint.actionIndex == 3 && checkpoint.path.size() == 2,
                "Shortest reachable stand should win");
        expect(RecordedRouteRecovery.choose(start, stands,
                Collections.emptyList(), 6, Collections.emptySet()) == null,
                "Unseen edges must not be traversed");
        expect(RecordedRouteRecovery.path(start, new RecordedRouteRecovery.Cell(1,0), graph,
                new HashSet<>(Collections.singletonList("0,0:1,0"))).isEmpty(),
                "A blocked link must be excluded");
        expect(RecordedRouteRecovery.adjacent(start, new RecordedRouteRecovery.Cell(1,1)),
                "Diagonal visual movement is one confirmed move");
        expect(!RecordedRouteRecovery.adjacent(start, new RecordedRouteRecovery.Cell(2,0)),
                "Two-tile jump is not a confirmed step");
        System.out.println("RecordedRouteRecoveryTest: 6 checks passed");
    }
}
