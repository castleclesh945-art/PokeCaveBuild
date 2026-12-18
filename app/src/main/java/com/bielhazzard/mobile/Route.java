package com.bielhazzard.mobile;

import com.bielhazzard.mobile.nav.RecordedRouteRecovery;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** Classic recorded gestures, plus optional image-confirmed SQM action anchors. */
final class Route {
    static final int LIMIT = 1800;
    private static final int MAX_EDGES = 16000;
    private static final int MAX_SQM = 1_000_000;
    final String target;
    final int width, height, rotation;
    final List<Step> steps = new ArrayList<>();
    final List<int[]> confirmedEdges = new ArrayList<>();
    boolean hasOrigin;
    String visualReference;
    int originX, originY;

    Route(String target, int width, int height, int rotation) {
        this.target = target;
        this.width = width;
        this.height = height;
        this.rotation = rotation;
    }

    boolean hasGestures() {
        for (Step step : steps) if (step.duration != 0 || step.mapDestination) return true;
        return false;
    }

    void setOrigin(int x, int y) {
        if (!hasOrigin) {
            hasOrigin = true;
            originX = x;
            originY = y;
        }
    }

    void confirmEdge(int x, int y, int newX, int newY) {
        RecordedRouteRecovery.Cell a = new RecordedRouteRecovery.Cell(x, y);
        RecordedRouteRecovery.Cell b = new RecordedRouteRecovery.Cell(newX, newY);
        if (!RecordedRouteRecovery.adjacent(a, b) || confirmedEdges.size() >= MAX_EDGES) return;
        String key = RecordedRouteRecovery.edgeKey(a, b);
        for (int[] edge : confirmedEdges) {
            if (RecordedRouteRecovery.edgeKey(
                    new RecordedRouteRecovery.Cell(edge[0], edge[1]),
                    new RecordedRouteRecovery.Cell(edge[2], edge[3])).equals(key)) return;
        }
        confirmedEdges.add(new int[]{x, y, newX, newY});
    }

    String encode() throws JSONException {
        JSONArray data = new JSONArray();
        for (Step step : steps) {
            JSONArray path = new JSONArray();
            for (float point : step.xy) path.put((double) point);
            JSONObject raw = new JSONObject().put("wait", step.wait).put("duration", step.duration)
                    .put("path", path);
            if (step.hasSqm()) raw.put("sqm", new JSONArray().put(step.sqmX).put(step.sqmY));
            if (step.mapDestination) raw.put("mapDestination", true);
            if (step.automaticStand) raw.put("automaticStand", true);
            data.put(raw);
        }
        JSONObject document = new JSONObject().put("version", 1).put("target", target)
                .put("width", width).put("height", height).put("rotation", rotation)
                .put("steps", data);
        document.putOpt("visualReference", visualReference);
        if (hasOrigin) document.put("originSqm", new JSONArray().put(originX).put(originY));
        JSONArray edges = new JSONArray();
        for (int[] edge : confirmedEdges) {
            edges.put(new JSONArray().put(edge[0]).put(edge[1]).put(edge[2]).put(edge[3]));
        }
        document.put("confirmedSqmEdges", edges);
        return document.toString();
    }

    static Route decode(String text) throws JSONException {
        JSONObject data = new JSONObject(text);
        if (data.getInt("version") != 1) throw new JSONException("Formato de rota incompatível");
        Route result = new Route(data.getString("target"), data.getInt("width"),
                data.getInt("height"), data.getInt("rotation"));
        result.visualReference = data.optString("visualReference", null);
        if (result.visualReference != null && result.visualReference.length() > 9_100_000)
            throw new JSONException("Referência visual muito grande");
        JSONArray steps = data.getJSONArray("steps");
        if (steps.length() > LIMIT || result.width <= 0 || result.height <= 0 || result.target.isEmpty())
            throw new JSONException("Rota inválida");
        for (int i = 0; i < steps.length(); i++) {
            JSONObject raw = steps.getJSONObject(i);
            long wait = raw.getLong("wait");
            long duration = raw.getLong("duration");
            JSONArray path = raw.getJSONArray("path");
            if (wait < 0 || wait > 120000 || duration < 0 || duration > 8000 || path.length() % 2 != 0
                    || path.length() > 800 || (duration == 0 ? path.length() != 0 : path.length() < 2))
                throw new JSONException("Gesto inválido");
            float[] coordinates = new float[path.length()];
            for (int j = 0; j < path.length(); j++) {
                double value = path.getDouble(j);
                int bound = j % 2 == 0 ? result.width : result.height;
                if (!(value >= 0 && value < bound)) throw new JSONException("Coordenada inválida");
                coordinates[j] = (float) value;
            }
            Step step = new Step(wait, duration, coordinates);
            if (raw.has("sqm")) {
                JSONArray sqm = raw.getJSONArray("sqm");
                if (sqm.length() != 2) throw new JSONException("Coordenada SQM inválida");
                step.sqmX = validatedSqm(sqm, 0);
                step.sqmY = validatedSqm(sqm, 1);
            }
            step.mapDestination = raw.optBoolean("mapDestination", false);
            if (step.mapDestination && !step.hasSqm())
                throw new JSONException("Destino SQM inválido");
            step.automaticStand = raw.optBoolean("automaticStand", false);
            if (step.automaticStand && (step.duration != 0 || !step.hasSqm()))
                throw new JSONException("Stand automático inválido");
            result.steps.add(step);
        }
        if (data.has("originSqm")) {
            JSONArray origin = data.getJSONArray("originSqm");
            if (origin.length() != 2) throw new JSONException("Origem SQM inválida");
            result.setOrigin(validatedSqm(origin, 0), validatedSqm(origin, 1));
        }
        JSONArray edges = data.optJSONArray("confirmedSqmEdges");
        if (edges != null) {
            if (edges.length() > MAX_EDGES) throw new JSONException("Mapa SQM muito grande");
            Set<String> unique = new HashSet<>();
            for (int i = 0; i < edges.length(); i++) {
                JSONArray raw = edges.getJSONArray(i);
                if (raw.length() != 4) throw new JSONException("Aresta SQM inválida");
                int ax = validatedSqm(raw, 0), ay = validatedSqm(raw, 1);
                int bx = validatedSqm(raw, 2), by = validatedSqm(raw, 3);
                RecordedRouteRecovery.Cell a = new RecordedRouteRecovery.Cell(ax, ay);
                RecordedRouteRecovery.Cell b = new RecordedRouteRecovery.Cell(bx, by);
                if (!RecordedRouteRecovery.adjacent(a, b))
                    throw new JSONException("Deslocamento SQM não confirmado");
                if (unique.add(RecordedRouteRecovery.edgeKey(a,b)))
                    result.confirmedEdges.add(new int[]{ax, ay, bx, by});
            }
        }
        return result;
    }

    private static int validatedSqm(JSONArray array, int index) throws JSONException {
        double number = array.getDouble(index);
        if (!Double.isFinite(number) || number != Math.rint(number) || Math.abs(number) > MAX_SQM)
            throw new JSONException("Coordenada relativa SQM fora do limite");
        return (int) number;
    }

    static final class Step {
        final long wait, duration;
        final float[] xy;
        int sqmX = Integer.MIN_VALUE, sqmY = Integer.MIN_VALUE;
        boolean automaticStand;
        boolean mapDestination;
        Step(long wait, long duration, float[] xy) {
            this.wait = wait;
            this.duration = duration;
            this.xy = xy;
        }
        Step atSqm(int x, int y, boolean automatic) {
            sqmX = x;
            sqmY = y;
            automaticStand = automatic;
            return this;
        }
        boolean hasSqm() { return sqmX != Integer.MIN_VALUE && sqmY != Integer.MIN_VALUE; }
    }
}
