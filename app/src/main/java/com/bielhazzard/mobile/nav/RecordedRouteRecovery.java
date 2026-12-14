package com.bielhazzard.mobile.nav;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Action-indexed checkpoints and paths limited to confirmed visual SQM edges. */
public final class RecordedRouteRecovery {
    private RecordedRouteRecovery() { }

    public static final class Cell {
        public final int x, y;
        public Cell(int x, int y) { this.x = x; this.y = y; }
        @Override public boolean equals(Object other) {
            if (!(other instanceof Cell)) return false;
            Cell value = (Cell) other;
            return value.x == x && value.y == y;
        }
        @Override public int hashCode() { return 31 * x + y; }
    }

    public static final class Checkpoint {
        public final int actionIndex;
        public final Cell cell;
        public Checkpoint(int actionIndex, int x, int y) {
            this.actionIndex = actionIndex;
            cell = new Cell(x, y);
        }
    }

    public static final class Choice {
        public final int actionIndex;
        public final List<Cell> path;
        public Choice(int actionIndex, List<Cell> path) {
            this.actionIndex = actionIndex;
            this.path = path;
        }
    }

    public static boolean adjacent(Cell a, Cell b) {
        int dx = Math.abs(a.x - b.x), dy = Math.abs(a.y - b.y);
        return dx <= 1 && dy <= 1 && dx + dy != 0;
    }

    public static List<Cell> path(Cell origin, Cell destination, List<int[]> confirmedEdges,
                                  Set<String> blocked) {
        Map<Cell, List<Cell>> graph = graph(confirmedEdges, blocked);
        return search(origin, destination, graph);
    }

    public static Choice choose(Cell origin, List<Checkpoint> checkpoints,
                                List<int[]> confirmedEdges, int progress, Set<String> blocked) {
        Map<Cell, List<Cell>> graph = graph(confirmedEdges, blocked);
        Choice best = null;
        for (Checkpoint checkpoint : checkpoints) {
            List<Cell> route = search(origin, checkpoint.cell, graph);
            if (route.isEmpty()) continue;
            Choice candidate = new Choice(checkpoint.actionIndex, route);
            if (best == null || better(candidate, best, progress)) best = candidate;
        }
        return best;
    }

    private static boolean better(Choice a, Choice b, int progress) {
        if (a.path.size() != b.path.size()) return a.path.size() < b.path.size();
        int aFuture = a.actionIndex > progress ? 1 : 0;
        int bFuture = b.actionIndex > progress ? 1 : 0;
        if (aFuture != bFuture) return aFuture < bFuture;
        int aGap = Math.abs(a.actionIndex - progress);
        int bGap = Math.abs(b.actionIndex - progress);
        return aGap != bGap ? aGap < bGap : a.actionIndex > b.actionIndex;
    }

    public static String edgeKey(Cell a, Cell b) {
        if (a.x > b.x || (a.x == b.x && a.y > b.y)) {
            Cell swap = a; a = b; b = swap;
        }
        return a.x + "," + a.y + ":" + b.x + "," + b.y;
    }

    private static Map<Cell, List<Cell>> graph(List<int[]> edges, Set<String> blocked) {
        Map<Cell, List<Cell>> graph = new HashMap<>();
        if (edges == null) return graph;
        for (int[] edge : edges) {
            if (edge == null || edge.length != 4) continue;
            Cell a = new Cell(edge[0], edge[1]), b = new Cell(edge[2], edge[3]);
            // The Android direction profile has four buttons; a diagonal SQM
            // is observed but cannot be commanded as a confirmed single edge.
            if (!adjacent(a, b) || Math.abs(a.x-b.x) + Math.abs(a.y-b.y) != 1
                    || (blocked != null && blocked.contains(edgeKey(a, b)))) continue;
            graph.computeIfAbsent(a, cell -> new ArrayList<>()).add(b);
            graph.computeIfAbsent(b, cell -> new ArrayList<>()).add(a);
        }
        return graph;
    }

    private static List<Cell> search(Cell origin, Cell goal, Map<Cell, List<Cell>> graph) {
        ArrayDeque<Cell> queue = new ArrayDeque<>();
        Map<Cell, Cell> parent = new HashMap<>();
        queue.add(origin);
        parent.put(origin, null);
        while (!queue.isEmpty()) {
            Cell current = queue.removeFirst();
            if (current.equals(goal)) {
                List<Cell> result = new ArrayList<>();
                for (Cell node = current; node != null; node = parent.get(node)) result.add(node);
                Collections.reverse(result);
                return result;
            }
            for (Cell next : graph.getOrDefault(current, Collections.emptyList())) {
                if (!parent.containsKey(next)) {
                    parent.put(next, current);
                    queue.addLast(next);
                }
            }
        }
        return Collections.emptyList();
    }
}
