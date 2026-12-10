package com.bielhazzard.mobile;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.AtomicFile;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.json.JSONObject;

final class Hunts {
    private static final int MAX_BYTES = 16 * 1024 * 1024;
    private final File directory;
    private final SharedPreferences prefs;

    Hunts(Context context) {
        directory = new File(context.getFilesDir(), "hunts");
        prefs = context.getSharedPreferences("hunts", Context.MODE_PRIVATE);
    }

    List<Entry> entries() {
        ArrayList<Entry> result = new ArrayList<>();
        File[] files = directory.listFiles((dir, name) -> name.endsWith(".json"));
        if (files == null) return result;
        for (File file : files) {
            String id = file.getName().substring(0, file.getName().length() - 5);
            try {
                JSONObject document = document(id);
                result.add(new Entry(id, document.getString("name"), document.getLong("created")));
            } catch (Exception ignored) {
                // An invalid file cannot block the rest of the collection.
            }
        }
        result.sort(Comparator.comparingLong((Entry entry) -> entry.created).reversed().thenComparing(entry -> entry.id));
        return result;
    }

    String selectedId() { return prefs.getString("selected", ""); }
    void select(String id) { prefs.edit().putString("selected", id).apply(); }

    Route selectedRoute() {
        String id = selectedId();
        if (!id.isEmpty()) {
            try { return Route.decode(document(id).getJSONObject("route").toString()); }
            catch (Exception ignored) { }
        }
        for (Entry entry : entries()) {
            try {
                Route route = Route.decode(document(entry.id).getJSONObject("route").toString());
                select(entry.id);
                return route;
            } catch (Exception ignored) { }
        }
        return null;
    }

    String save(Route route, String name) throws Exception {
        if (!route.hasGestures()) throw new IOException("A hunt precisa ter pelo menos um gesto.");
        String cleaned = name == null ? "" : name.trim();
        if (cleaned.isEmpty()) {
            cleaned = "Hunt " + new SimpleDateFormat("dd/MM HH:mm:ss", Locale.getDefault()).format(new Date());
        }
        if (cleaned.length() > 80) cleaned = cleaned.substring(0, 80);
        long now = System.currentTimeMillis();
        JSONObject document = new JSONObject().put("format", "BielHazzardAndroidHunt")
                .put("version", 1).put("name", cleaned).put("created", now)
                .put("route", new JSONObject(route.encode()));
        if (!directory.isDirectory() && !directory.mkdirs()) throw new IOException("Não foi possível salvar as hunts.");
        String id = UUID.randomUUID().toString();
        write(id, document);
        select(id);
        return cleaned;
    }

    void rename(String id, String name) throws Exception {
        String cleaned = name.trim();
        if (cleaned.isEmpty() || cleaned.length() > 80) throw new IOException("Nome de hunt inválido.");
        write(id, document(id).put("name", cleaned));
    }

    void delete(String id) throws IOException {
        File path = entryPath(id);
        new AtomicFile(path).delete();
        if (path.exists()) throw new IOException("Não foi possível excluir a hunt.");
        if (id.equals(selectedId())) select("");
    }

    private void write(String id, JSONObject document) throws IOException {
        byte[] data = document.toString().getBytes(StandardCharsets.UTF_8);
        if (data.length > MAX_BYTES) throw new IOException("Hunt muito grande.");
        AtomicFile file = new AtomicFile(entryPath(id));
        FileOutputStream output = file.startWrite();
        try {
            output.write(data);
            file.finishWrite(output);
        } catch (IOException error) {
            file.failWrite(output);
            throw error;
        }
    }

    byte[] exportEntry(String id) throws Exception {
        return document(id).toString().getBytes(StandardCharsets.UTF_8);
    }

    String importFrom(InputStream input) throws Exception {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        byte[] buffer = new byte[8192];
        for (int count; (count = input.read(buffer)) >= 0;) {
            if (bytes.size() + count > MAX_BYTES) throw new IOException("Arquivo muito grande.");
            bytes.write(buffer, 0, count);
        }
        JSONObject data = new JSONObject(new String(bytes.toByteArray(), StandardCharsets.UTF_8));
        if ("BielHazzardAndroidHunt".equals(data.optString("format")) && data.optInt("version") == 1) {
            return save(Route.decode(data.getJSONObject("route").toString()), data.optString("name"));
        }
        if (data.has("target") && data.has("steps")) return save(Route.decode(data.toString()), "");
        throw new IOException("Escolha um arquivo de hunt do Biel Hazzard Mobile.");
    }

    private File entryPath(String id) throws IOException {
        if (!id.matches("[0-9a-f-]{36}")) throw new IOException("Hunt inválida.");
        return new File(directory, id + ".json");
    }

    private JSONObject document(String id) throws Exception {
        File path = entryPath(id);
        if (path.length() > MAX_BYTES) throw new IOException("Arquivo muito grande.");
        return new JSONObject(new String(new AtomicFile(path).readFully(), StandardCharsets.UTF_8));
    }

    static final class Entry {
        final String id, name;
        final long created;
        Entry(String id, String name, long created) {
            this.id = id;
            this.name = name;
            this.created = created;
        }
    }
}
