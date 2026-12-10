package com.bielhazzard.mobile;

import java.util.ArrayList;
import java.util.List;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

final class Route {
    static final int LIMIT = 1800;
    final String target;
    final int width, height, rotation;
    final List<Step> steps = new ArrayList<>();

    Route(String target, int width, int height, int rotation) {
        this.target = target;
        this.width = width;
        this.height = height;
        this.rotation = rotation;
    }

    boolean hasGestures() {
        for (Step step : steps) if (step.duration != 0) return true;
        return false;
    }

    String encode() throws JSONException {
        JSONArray data = new JSONArray();
        for (Step step : steps) {
            JSONArray path = new JSONArray();
            for (float point : step.xy) path.put((double) point);
            data.put(new JSONObject().put("wait", step.wait).put("duration", step.duration).put("path", path));
        }
        return new JSONObject().put("version", 1).put("target", target).put("width", width)
                .put("height", height).put("rotation", rotation).put("steps", data).toString();
    }

    static Route decode(String text) throws JSONException {
        JSONObject data = new JSONObject(text);
        if (data.getInt("version") != 1) throw new JSONException("Formato de rota incompat�vel");
        Route result = new Route(data.getString("target"), data.getInt("width"), data.getInt("height"), data.getInt("rotation"));
        JSONArray steps = data.getJSONArray("steps");
        if (steps.length() > LIMIT || result.width <= 0 || result.height <= 0 || result.target.isEmpty())
            throw new JSONException("Rota inv�lida");
        for (int i = 0; i < steps.length(); i++) {
            JSONObject raw = steps.getJSONObject(i);
            long wait = raw.getLong("wait");
            long duration = raw.getLong("duration");
            JSONArray path = raw.getJSONArray("path");
            if (wait < 0 || wait > 120000 || duration < 0 || duration > 8000 || path.length() % 2 != 0
                    || path.length() > 800 || (duration == 0 ? path.length() != 0 : path.length() < 2))
                throw new JSONException("Gesto inv�lido");
            float[] coordinates = new float[path.length()];
            for (int j = 0; j < path.length(); j++) {
                double value = path.getDouble(j);
                int bound = j % 2 == 0 ? result.width : result.height;
                if (!(value >= 0 && value < bound)) throw new JSONException("Coordenada inv�lida");
                coordinates[j] = (float) value;
            }
            result.steps.add(new Step(wait, duration, coordinates));
        }
        return result;
    }

    static final class Step {
        final long wait, duration;
        final float[] xy;
        Step(long wait, long duration, float[] xy) {
            this.wait = wait;
            this.duration = duration;
            this.xy = xy;
        }
    }
}
