package com.bielhazzard.mobile;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.Matrix;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;
import com.bielhazzard.mobile.nav.BattleSlot;
import com.bielhazzard.mobile.nav.DestinationProgress;
import com.bielhazzard.mobile.nav.VisualHunt;
import org.json.JSONArray;
import org.json.JSONObject;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;

/** Fixed minimap destinations and an independently controlled attack tap loop. */
final class HuntPanel {
    static final class Region {
        final int x, y, w, h, screenW, screenH;
        Region(int x, int y, int w, int h, int screenW, int screenH) {
            if (w < 8 || h < 8 || w > 420 || h > 420 || x < 0 || y < 0
                    || x + w > screenW || y + h > screenH) throw new IllegalArgumentException("Área inválida.");
            this.x = x; this.y = y; this.w = w; this.h = h;
            this.screenW = screenW; this.screenH = screenH;
        }
    }

    static final class Frame {
        final Region region;
        final byte[] pixels;
        final long timestamp;
        Frame(Region region, byte[] pixels, long timestamp) {
            this.region = region; this.pixels = pixels; this.timestamp = timestamp;
        }
    }

    private static final class Destination {
        final int x, y;
        final long[][] terrain;
        Destination(int x, int y, long[][] terrain) {
            this.x = x; this.y = y; this.terrain = terrain;
        }
    }

    private final RecorderService service;
    private final WindowManager window;
    private final SharedPreferences files;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final List<Destination> points = new ArrayList<>();
    private final List<long[]> attacks = new ArrayList<>();
    private LinearLayout panel;
    private TextView status, attackStatus;
    private View touchLayer;
    private AlertDialog dialog;
    private Region region;
    private String target = "";
    private int markerX, markerY, markerMask;
    private boolean recording, attacking, gestureBusy, repeating = true, driving, testing;
    private int index, attackIndex, skipped;
    private long started, nextAttack, lastAttack, frameAt, unavailableSince;
    private int[] lastTarget;
    private byte[] lastPixels;
    private DestinationProgress destinationProgress;
    private int markerCalibration;
    private final List<Point> pokeSlots = new ArrayList<>();
    private List<Point> pokeDraft;
    private Point pokeSize;
    private String pokeGame = "";
    private int pokeIndex;
    private boolean cyclingPoke, targetingBattle, calibratingBattle;
    private long nextPoke, battleFrameAt;
    private Region battleRegion;
    private BattleSlot battleSlot;
    private String battleGame = "";
    private TextView extraStatus;

    HuntPanel(RecorderService service, WindowManager window) {
        this.service = service;
        this.window = window;
        files = service.getSharedPreferences("fixed_map_hunts", Context.MODE_PRIVATE);
        loadPokeBar();
    }

    void show() {
        if (panel != null) return;
        panel = new LinearLayout(service);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setBackgroundColor(0xee101d2b);
        row(action("Minimapa", this::configure), action("Marcar ponto", this::mark),
                action("Destinos", this::list), action("Fechar", this::close));
        row(action("Rodar Hunt", this::start), action("Parar Hunt", () -> stop("Hunt parada.")),
                action(repeating ? "Repetir ✓" : "Repetir ✕", this::toggleRepeat));
        row(action("Gravar ataques", this::record), action("Rodar/parar ataques", this::toggleAttacks));
        row(action("Salvar Hunt", this::save), action("Carregar Hunt", this::load));
        row(action("Poké Bar", this::showPokeBar), action("Battle", this::showBattle));
        status = label("Abra o jogo, ative a captura e selecione o minimapa.");
        attackStatus = label("Ataques parados.");
        extraStatus = label("Poké Bar e Battle parados.");
        addPanel();
        ScreenCaptureService.huntRegion = region;
        ScreenCaptureService.battleRegion = battleRegion;
        main.post(tick);
    }

    private TextView label(String text) {
        TextView view = new TextView(service);
        view.setTextColor(0xfff0f5ff);
        view.setTextSize(11);
        view.setMaxLines(2);
        view.setText(text);
        panel.addView(view);
        return view;
    }

    private static final class Action {
        final String title;
        final Runnable run;
        Action(String title, Runnable run) { this.title = title; this.run = run; }
    }

    private Action action(String title, Runnable run) { return new Action(title, run); }

    private void row(Action... entries) {
        LinearLayout row = new LinearLayout(service);
        for (Action action : entries) {
            Button button = new Button(service);
            button.setAllCaps(false);
            button.setText(action.title);
            button.setTextSize(11);
            button.setMinWidth(0);
            button.setMinimumWidth(0);
            button.setPadding(6, 0, 6, 0);
            button.setOnClickListener(view -> {
                action.run.run();
                if (view.getTag() != null) button.setText(repeating ? "Repetir ✓" : "Repetir ✕");
            });
            if (action.title.startsWith("Repetir ")) button.setTag(Boolean.TRUE);
            row.addView(button, new LinearLayout.LayoutParams(-2, (int)(37 * service.getResources().getDisplayMetrics().density)));
        }
        panel.addView(row);
    }

    private void addPanel() {
        WindowManager.LayoutParams params = layout(-2, -2, WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL);
        params.gravity = Gravity.TOP | Gravity.LEFT;
        window.addView(panel, params);
    }

    private WindowManager.LayoutParams layout(int w, int h, int flags) {
        return new WindowManager.LayoutParams(w, h, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                flags | WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE, PixelFormat.TRANSLUCENT);
    }

    private interface Tap { void at(int x, int y); }

    private void pick(Tap action) {
        removePicker();
        touchLayer = new View(service);
        touchLayer.setOnTouchListener((view, event) -> {
            if (event.getActionMasked() == MotionEvent.ACTION_UP)
                action.at(Math.round(event.getRawX()), Math.round(event.getRawY()));
            return true;
        });
        window.removeViewImmediate(panel);
        window.addView(touchLayer, layout(-1, -1, WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN));
        addPanel();
    }

    private void removePicker() {
        if (touchLayer == null) return;
        window.removeViewImmediate(touchLayer);
        touchLayer = null;
    }

    private boolean editable() {
        if (driving || attacking || recording || cyclingPoke || targetingBattle || pokeDraft != null || calibratingBattle) {
            status.setText("Pare os modos ativos para editar.");
            return false;
        }
        return true;
    }

    private void configure() {
        if (!editable()) return;
        markerCalibration++;
        removePicker();
        String game = service.huntForeground();
        RecorderService.foregroundPackage = game;
        if (game.isEmpty() || game.equals(service.getPackageName())) {
            status.setText("Abra o jogo antes de selecionar o minimapa.");
            return;
        }
        String selected = service.getSharedPreferences("settings", Context.MODE_PRIVATE).getString("capture_game", "");
        if (!selected.isEmpty() && !game.equals(selected)) {
            status.setText("Abra o jogo escolhido para captura.");
            return;
        }
        if (!points.isEmpty()) {
            if (!game.equals(target)) { status.setText("Abra o jogo da Hunt carregada."); return; }
            calibrateMarker();
            return;
        }
        status.setText("Toque no canto superior esquerdo do minimapa.");
        pick((x1, y1) -> {
            status.setText("Toque no canto inferior direito do minimapa.");
            pick((x2, y2) -> {
                removePicker();
                Point size = service.huntDisplay();
                try {
                    if (x2 - x1 < 40 || y2 - y1 < 40) throw new IllegalArgumentException();
                    region = new Region(x1, y1, x2 - x1, y2 - y1, size.x, size.y);
                    target = game;
                    ScreenCaptureService.huntRegion = region;
                    markerMask = 0;
                    calibrateMarker();
                } catch (IllegalArgumentException error) {
                    status.setText("Selecione o interior do minimapa, entre 40 e 420 pixels por lado.");
                }
            });
        });
    }

    private void calibrateMarker() {
        int run = ++markerCalibration;
        status.setText("Procurando a cruz no minimapa…");
        findAutomaticMarker(run, SystemClock.uptimeMillis() + 1000, 0L, null);
    }

    private void findAutomaticMarker(int run, long deadline, long sampledAt, int[] previous) {
        if (panel == null || run != markerCalibration) return;
        Frame frame = freshFrame();
        if (frame != null && frame.timestamp != sampledAt) {
            int[] candidate = VisualHunt.detectMarker(frame.pixels, region.w, region.h);
            if (candidate != null && Arrays.equals(candidate, previous)) {
                applyMarker(candidate);
                return;
            }
            sampledAt = frame.timestamp;
            previous = candidate;
        }
        if (SystemClock.uptimeMillis() >= deadline) {
            chooseMarker();
            return;
        }
        long frameTime = sampledAt;
        int[] reference = previous;
        main.postDelayed(() -> findAutomaticMarker(run, deadline, frameTime, reference), 100);
    }

    private void applyMarker(int[] marker) {
        markerX = marker[0]; markerY = marker[1]; markerMask = marker[2];
        status.setText("Minimapa configurado. Toque em Marcar ponto.");
    }

    private void chooseMarker() {
        status.setText("Toque perto da cruz branca. A próxima tela amplia a região.");
        pick((x, y) -> {
            removePicker();
            Frame frame = freshFrame();
            int mx = x - region.x, my = y - region.y;
            if (frame == null || mx < 0 || my < 0 || mx >= region.w || my >= region.h) {
                status.setText("Toque dentro do minimapa com a captura ativa.");
                return;
            }
            showMarkerPreview(frame, mx, my);
        });
    }

    private void showMarkerPreview(Frame frame, int x, int y) {
        final int side = Math.min(41, Math.min(frame.region.w, frame.region.h));
        final int left = Math.max(0, Math.min(frame.region.w - side, x - side / 2));
        final int top = Math.max(0, Math.min(frame.region.h - side, y - side / 2));
        int[] colors = new int[side * side];
        for (int row = 0; row < side; row++) for (int col = 0; col < side; col++) {
            int value = frame.pixels[(top + row) * frame.region.w + left + col] & 255;
            colors[row * side + col] = 0xff000000 | (value << 16) | (value << 8) | value;
        }
        Bitmap bitmap = Bitmap.createBitmap(colors, side, side, Bitmap.Config.ARGB_8888);
        bitmap.setDensity(Bitmap.DENSITY_NONE);
        LinearLayout content = new LinearLayout(service);
        content.setOrientation(LinearLayout.VERTICAL);
        TextView tip = new TextView(service);
        tip.setText("Toque na cruz nesta imagem ampliada.");
        content.addView(tip);
        ImageView preview = new ImageView(service);
        preview.setImageBitmap(bitmap);
        preview.getDrawable().setFilterBitmap(false);
        preview.setScaleType(ImageView.ScaleType.FIT_CENTER);
        preview.setContentDescription("Imagem ampliada do minimapa");
        int previewHeight = Math.min(frame.region.screenH / 2, frame.region.screenW / 2);
        content.addView(preview, new LinearLayout.LayoutParams(-1, previewHeight));
        showDialog(new AlertDialog.Builder(service).setTitle("Selecionar a cruz").setView(content)
                .setNegativeButton("Cancelar", null));
        AlertDialog currentDialog = dialog;
        preview.setOnTouchListener((view, event) -> {
            if (event.getActionMasked() != MotionEvent.ACTION_UP) return true;
            Matrix inverse = new Matrix();
            if (!preview.getImageMatrix().invert(inverse)) return true;
            float[] point = {event.getX(), event.getY()};
            inverse.mapPoints(point);
            if (point[0] < 0 || point[1] < 0 || point[0] >= side || point[1] >= side) return true;
            int[] marker = VisualHunt.snapMarker(frame.pixels, frame.region.w, frame.region.h,
                    left + (int) point[0], top + (int) point[1]);
            if (marker == null) {
                tip.setText("Não encontrei a cruz perto desse toque. Toque mais perto do centro.");
                return true;
            }
            applyMarker(marker);
            currentDialog.dismiss();
            return true;
        });
    }

    private Frame freshFrame() {
        Frame frame = ScreenCaptureService.huntFrame;
        return frame != null && frame.region == region && System.nanoTime() - frame.timestamp < 900_000_000L
                ? frame : null;
    }

    private void mark() {
        if (!editable()) return;
        if (markerMask == 0 || !gameVisible() || freshFrame() == null) { status.setText("Configure o minimapa com a captura ativa."); return; }
        status.setText("Toque no destino no minimapa.");
        pick((x, y) -> {
            removePicker();
            Frame frame = freshFrame();
            int px = x - region.x, py = y - region.y;
            if (frame == null || px < 3 || py < 3 || px >= region.w - 3 || py >= region.h - 3) {
                status.setText("Marque um ponto dentro do minimapa.");
                return;
            }
            int[] player = VisualHunt.findMarker(frame.pixels, region.w, region.h, markerMask, markerX, markerY);
            if (player == null) { status.setText("A cruz do personagem precisa estar visível."); return; }
            long[][] terrain = VisualHunt.reference(frame.pixels, region.w, region.h, player[0], player[1]);
            int[] check = VisualHunt.locate(frame.pixels, region.w, region.h, terrain, px, py, player);
            if (check == null || check[0] != px || check[1] != py) {
                status.setText("Terreno repetido. Aproxime o minimapa e marque em uma área com mais detalhes.");
                return;
            }
            points.add(new Destination(px, py, terrain));
            status.setText("Destino " + points.size() + " marcado.");
        });
    }

    private void toggleRepeat() { repeating = !repeating; }

    private void start() { startAt(0, false); }

    private void startAt(int point, boolean single) {
        if (driving || recording || pokeDraft != null || calibratingBattle || markerMask == 0 || points.isEmpty() || !gameVisible()) {
            status.setText("Abra o jogo e configure a Hunt antes de rodar.");
            return;
        }
        removePicker();
        index = point; testing = single; driving = true; skipped = 0;
        resetLeg();
    }

    private void resetLeg() {
        started = SystemClock.uptimeMillis();
        frameAt = unavailableSince = 0;
        destinationProgress = new DestinationProgress();
        lastTarget = null;
        lastPixels = null;
        status.setText("Destino " + (index + 1) + " de " + points.size() + skippedStatus());
    }

    private void stop(String message) { driving = false; status.setText(message); }

    private boolean gameVisible() {
        return region != null && target.equals(RecorderService.foregroundPackage) && geometryMatches();
    }

    private boolean geometryMatches() {
        Point size = service.huntDisplay();
        return size.x == region.screenW && size.y == region.screenH;
    }

    private final Runnable tick = new Runnable() {
        @Override public void run() {
            if (panel == null) return;
            if (dialog == null && touchLayer == null) {
                if (driving) drive();
                if (targetingBattle) targetBattle();
                if (cyclingPoke) cyclePoke();
                if (attacking) attack();
            }
            main.postDelayed(this, 45);
        }
    };

    private void drive() {
        long now = SystemClock.uptimeMillis();
        if (!gameVisible()) { stop("Hunt parada: jogo oculto ou orientação alterada."); return; }
        Frame frame = freshFrame();
        if (frame == null) {
            if (unavailableSince == 0) unavailableSince = now;
            destinationProgress.missing();
            lastTarget = null;
            status.setText("Aguardando imagem do minimapa.");
            if (now - unavailableSince >= 15000) stop("A captura do minimapa ficou indisponível.");
            return;
        }
        if (unavailableSince != 0) {
            started += now - unavailableSince;
            unavailableSince = 0;
            status.setText("Destino " + (index + 1) + " de " + points.size() + skippedStatus());
        }
        if (frame.timestamp == frameAt) return;
        frameAt = frame.timestamp;
        Destination point = points.get(index);
        int[] player = cachedPlayer;
        int[] found = cachedTarget;
        if (!Arrays.equals(lastPixels, frame.pixels)) {
            player = VisualHunt.findMarker(frame.pixels, region.w, region.h, markerMask, markerX, markerY);
            found = VisualHunt.locate(frame.pixels, region.w, region.h, point.terrain, point.x, point.y, player);
            lastPixels = frame.pixels;
            cachedPlayer = player; cachedTarget = found;
        }
        if (found == null || player == null) {
            destinationProgress.missing();
            lastTarget = null;
            if (now - started >= 45000) stop("Destino " + (index + 1) + ": posição indisponível no minimapa.");
            return;
        }
        int dx = found[0] - player[0], dy = found[1] - player[1];
        destinationProgress.observe(dx, dy);
        if (destinationProgress.arrived()) {
            advance();
            return;
        }
        if (now - started >= 45000) {
            int distance = Math.max(Math.abs(dx), Math.abs(dy));
            if (!testing && destinationProgress.tapped() && distance > 2) {
                skipped++;
                advance();
            } else stop("Destino " + (index + 1) + ": chegada não confirmada. Diferença de " + distance + " px.");
            return;
        }
        boolean inside = found[0] >= 3 && found[1] >= 3 && found[0] < region.w - 3 && found[1] < region.h - 3;
        if (inside && Arrays.equals(lastTarget, found) && destinationProgress.canTap(now, dx, dy)
                && tap(region.x + found[0], region.y + found[1])) destinationProgress.sent(now, dx, dy);
        lastTarget = found;
    }

    private String skippedStatus() {
        return skipped == 0 ? "" : " · Pulados por diferença de pixels: " + skipped;
    }

    private void advance() {
        if (testing) {
            stop("Destino alcançado.");
        } else if (index + 1 == points.size() && !repeating) {
            stop("Hunt concluída." + skippedStatus());
        } else {
            index = (index + 1) % points.size();
            resetLeg();
        }
    }

    private int[] cachedPlayer, cachedTarget;

    private boolean tap(int x, int y) {
        if (gestureBusy) return false;
        Path path = new Path();
        path.moveTo(x, y);
        GestureDescription gesture = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(path, 0, 42)).build();
        gestureBusy = service.dispatchGesture(gesture, new AccessibilityService.GestureResultCallback() {
            @Override public void onCompleted(GestureDescription ignored) { gestureBusy = false; }
            @Override public void onCancelled(GestureDescription ignored) { gestureBusy = false; }
        }, main);
        return gestureBusy;
    }

    private void record() {
        if (recording) {
            recording = false; removePicker();
            attackStatus.setText(attacks.size() + " toques gravados.");
            return;
        }
        if (!editable() || !gameVisible()) { attackStatus.setText("Configure o minimapa antes de gravar ataques."); return; }
        attacks.clear(); recording = true;
        lastAttack = 0;
        attackStatus.setText("Toque nos atalhos de ataque. Toque em Gravar ataques para encerrar.");
        pick((x, y) -> {
            long now = SystemClock.uptimeMillis();
            attacks.add(new long[]{x, y, lastAttack == 0 ? 0 : now - lastAttack});
            lastAttack = now;
            attackStatus.setText("Toques de ataque gravados: " + attacks.size() + ". Toque em Gravar para encerrar.");
        });
    }

    private void toggleAttacks() {
        if (attacking) { attacking = false; attackStatus.setText("Ataques parados."); return; }
        if (recording || pokeDraft != null || calibratingBattle || attacks.isEmpty() || !gameVisible()) { attackStatus.setText("Grave os ataques antes de iniciar."); return; }
        removePicker();
        attacking = true; attackIndex = 0; nextAttack = SystemClock.uptimeMillis();
        attackStatus.setText("Ataques rodando.");
    }

    private void attack() {
        if (!gameVisible()) { attacking = false; attackStatus.setText("Ataques parados: jogo oculto."); return; }
        long now = SystemClock.uptimeMillis();
        if (now < nextAttack) return;
        long[] action = attacks.get(attackIndex);
        if (tap((int)action[0], (int)action[1])) {
            attackIndex = (attackIndex + 1) % attacks.size();
            nextAttack = now + Math.max(attackIndex == 0 ? 100 : 45, attacks.get(attackIndex)[2]);
        }
    }

    private String selectedGame() {
        String game = service.huntForeground();
        String configured = service.getSharedPreferences("settings", Context.MODE_PRIVATE)
                .getString("capture_game", "");
        if (game.isEmpty() || game.equals(service.getPackageName()) ||
                (!configured.isEmpty() && !configured.equals(game))) return "";
        RecorderService.foregroundPackage = game;
        return game;
    }

    private void showPokeBar() {
        if (pokeDraft != null) {
            if (pokeDraft.size() < 2) { extraStatus.setText("Marque pelo menos dois Pokémon."); return; }
            pokeSlots.clear();
            pokeSlots.addAll(pokeDraft);
            pokeDraft = null;
            removePicker();
            savePokeBar();
            extraStatus.setText("Poké Bar calibrada. Abra a aba para iniciar.");
            return;
        }
        if (recording || calibratingBattle) return;
        showDialog(new AlertDialog.Builder(service).setTitle("Poké Bar")
                .setMessage("Troca em ordem a cada 1 s. Pontos marcados: " + pokeSlots.size())
                .setNeutralButton("Calibrar", (d, i) -> main.post(this::calibratePokeBar))
                .setPositiveButton(cyclingPoke ? "Parar" : "Iniciar", (d, i) -> main.post(this::togglePokeBar))
                .setNegativeButton("Fechar", null));
    }

    private void calibratePokeBar() {
        if (!editable()) return;
        String game = selectedGame();
        if (game.isEmpty()) { extraStatus.setText("Abra o jogo escolhido para calibrar a Poké Bar."); return; }
        pokeGame = game;
        pokeSize = service.huntDisplay();
        pokeDraft = new ArrayList<>();
        extraStatus.setText("Toque em cada Pokémon na ordem. Use Poké Bar para salvar.");
        pick((x, y) -> {
            if (x < 0 || y < 0 || x >= pokeSize.x || y >= pokeSize.y) return;
            for (Point slot : pokeDraft) if (Math.abs(slot.x-x) <= 5 && Math.abs(slot.y-y) <= 5) {
                extraStatus.setText("Esse Pokémon já foi marcado.");
                return;
            }
            pokeDraft.add(new Point(x, y));
            extraStatus.setText(pokeDraft.size() + " Pokémon marcados. Toque em Poké Bar para salvar.");
        });
    }

    private void savePokeBar() {
        JSONArray values = new JSONArray();
        for (Point slot : pokeSlots) values.put(numbers(slot.x, slot.y));
        service.getSharedPreferences("poke_bar", Context.MODE_PRIVATE).edit()
                .putString("game", pokeGame).putInt("width", pokeSize.x).putInt("height", pokeSize.y)
                .putString("points", values.toString()).apply();
    }

    private void loadPokeBar() {
        SharedPreferences config = service.getSharedPreferences("poke_bar", Context.MODE_PRIVATE);
        pokeSlots.clear();
        pokeGame = config.getString("game", "");
        pokeSize = new Point(config.getInt("width", 0), config.getInt("height", 0));
        try {
            JSONArray values = new JSONArray(config.getString("points", "[]"));
            for (int i = 0; i < values.length(); i++) {
                JSONArray spot = values.getJSONArray(i);
                pokeSlots.add(new Point(spot.getInt(0), spot.getInt(1)));
            }
        } catch (org.json.JSONException error) { pokeSlots.clear(); }
    }

    private void togglePokeBar() {
        if (cyclingPoke) { cyclingPoke = false; extraStatus.setText("Poké Bar parada."); return; }
        if (pokeSlots.size() < 2 || !pokeGame.equals(selectedGame()) || !pokeSize.equals(service.huntDisplay())) {
            extraStatus.setText("Calibre a Poké Bar com o jogo aberto.");
            return;
        }
        pokeIndex = 0;
        nextPoke = SystemClock.uptimeMillis();
        cyclingPoke = true;
        extraStatus.setText("Poké Bar rodando.");
    }

    private void cyclePoke() {
        if (!pokeGame.equals(RecorderService.foregroundPackage) || !pokeSize.equals(service.huntDisplay())) {
            cyclingPoke = false;
            extraStatus.setText("Poké Bar parada: jogo oculto ou orientação alterada.");
            return;
        }
        long now = SystemClock.uptimeMillis();
        if (now < nextPoke) return;
        Point slot = pokeSlots.get(pokeIndex);
        if (tap(slot.x, slot.y)) {
            pokeIndex = (pokeIndex + 1) % pokeSlots.size();
            nextPoke = now + 1000;
        }
    }

    private void showBattle() {
        if (recording || pokeDraft != null) return;
        if (calibratingBattle) {
            calibratingBattle = false;
            removePicker();
            extraStatus.setText("Calibração do Battle cancelada.");
            return;
        }
        showDialog(new AlertDialog.Builder(service).setTitle("Battle")
                .setMessage("Marca o segundo Pokémon quando ele aparece na lista.")
                .setNeutralButton("Calibrar", (d, i) -> main.post(this::calibrateBattle))
                .setPositiveButton(targetingBattle ? "Parar" : "Iniciar", (d, i) -> main.post(this::toggleBattle))
                .setNegativeButton("Fechar", null));
    }

    private void calibrateBattle() {
        if (!editable()) return;
        String game = selectedGame();
        if (game.isEmpty()) { extraStatus.setText("Abra o jogo e ative a captura."); return; }
        calibratingBattle = true;
        extraStatus.setText("Com a 2ª linha vazia, toque no canto superior esquerdo da área do ícone.");
        pick((left, top) -> {
            extraStatus.setText("Toque no canto inferior direito da área do ícone da 2ª linha.");
            pick((right, bottom) -> {
                removePicker();
                Point screen = service.huntDisplay();
                try {
                    battleRegion = new Region(left, top, right-left, bottom-top, screen.x, screen.y);
                } catch (IllegalArgumentException error) {
                    calibratingBattle = false;
                    extraStatus.setText("Área inválida. Marque os dois cantos só da segunda linha.");
                    return;
                }
                battleSlot = null;
                ScreenCaptureService.battleRegion = battleRegion;
                battleGame = game;
                saveEmptyBattleFrame(SystemClock.uptimeMillis() + 2000);
            });
        });
    }

    private void saveEmptyBattleFrame(long deadline) {
        if (!calibratingBattle || panel == null) return;
        Frame frame = ScreenCaptureService.battleFrame;
        if (frame != null && frame.region == battleRegion && System.nanoTime() - frame.timestamp < 900_000_000L) {
            battleSlot = new BattleSlot(frame.pixels);
            calibratingBattle = false;
            extraStatus.setText("Battle calibrado. Abra a aba para iniciar.");
        } else if (SystemClock.uptimeMillis() >= deadline) {
            calibratingBattle = false;
            extraStatus.setText("Captura indisponível. Ative a captura e calibre o Battle novamente.");
        } else main.postDelayed(() -> saveEmptyBattleFrame(deadline), 100);
    }

    private void toggleBattle() {
        if (targetingBattle) { targetingBattle = false; extraStatus.setText("Battle parado."); return; }
        if (battleSlot == null || !battleGame.equals(selectedGame())) {
            extraStatus.setText("Calibre o segundo espaço vazio antes de iniciar.");
            return;
        }
        battleSlot.missing();
        battleFrameAt = 0;
        targetingBattle = true;
        extraStatus.setText("Battle observando a segunda linha.");
    }

    private void targetBattle() {
        Point size = service.huntDisplay();
        if (!battleGame.equals(RecorderService.foregroundPackage) ||
                size.x != battleRegion.screenW || size.y != battleRegion.screenH) {
            targetingBattle = false;
            extraStatus.setText("Battle parado: jogo oculto ou orientação alterada.");
            return;
        }
        Frame frame = ScreenCaptureService.battleFrame;
        if (frame == null || frame.region != battleRegion || System.nanoTime() - frame.timestamp > 900_000_000L) {
            battleSlot.missing();
            return;
        }
        if (frame.timestamp != battleFrameAt) {
            battleFrameAt = frame.timestamp;
            battleSlot.observe(frame.pixels);
        }
        if (battleSlot.shouldTarget() && tap(battleRegion.x + battleRegion.w / 2, battleRegion.y + battleRegion.h / 2))
            battleSlot.targeted();
    }

    private void list() {
        if (!editable()) return;
        removePicker();
        String[] labels = new String[points.size()];
        for (int i = 0; i < labels.length; i++) labels[i] = "Destino " + (i + 1);
        showDialog(new AlertDialog.Builder(service).setTitle("Destinos da Hunt")
                .setItems(labels, (d, index) -> showDialog(new AlertDialog.Builder(service).setTitle(labels[index])
                        .setItems(new String[]{"Testar destino", "Apagar destino"}, (action, choice) -> {
                            if (choice == 0) main.post(() -> startAt(index, true));
                            else { points.remove(index); status.setText("Destino apagado. Salve para guardar."); }
                        }).setNegativeButton("Voltar", null)))
                .setNegativeButton("Fechar", null));
    }

    private void showDialog(AlertDialog.Builder builder) {
        AlertDialog next = builder.create();
        dialog = next;
        next.getWindow().setType(WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY);
        next.setOnDismissListener(ignored -> { if (dialog == next) dialog = null; });
        next.show();
    }

    private void save() {
        if (!editable() || points.isEmpty() || markerMask == 0) { status.setText("Marque destinos antes de salvar."); return; }
        removePicker();
        EditText name = new EditText(service);
        name.setSingleLine(true);
        name.setHint("Nome da Hunt");
        showDialog(new AlertDialog.Builder(service).setTitle("Salvar Hunt").setView(name)
                .setNegativeButton("Cancelar", null).setPositiveButton("Salvar", (d, i) -> {
                    String key = name.getText().toString().trim();
                    if (key.isEmpty()) { status.setText("Dê um nome à Hunt."); return; }
                    if (files.contains(key)) {
                        showDialog(new AlertDialog.Builder(service).setTitle("Substituir " + key + "?")
                                .setNegativeButton("Cancelar", null).setPositiveButton("Salvar", (ask, ok) -> store(key)));
                    } else store(key);
                }));
    }

    private static JSONArray numbers(long... values) {
        JSONArray list = new JSONArray();
        for (long item : values) list.put(item);
        return list;
    }

    private void store(String name) {
        try {
            JSONObject data = new JSONObject().put("target", target)
                    .put("region", numbers(region.x, region.y, region.w, region.h, region.screenW, region.screenH))
                    .put("marker", numbers(markerX, markerY, markerMask));
            JSONArray destinations = new JSONArray(), taps = new JSONArray();
            for (Destination point : points) {
                JSONArray patches = new JSONArray();
                for (long[] patch : point.terrain) patches.put(numbers(patch));
                destinations.put(new JSONObject().put("xy", numbers(point.x, point.y)).put("terrain", patches));
            }
            for (long[] tap : attacks) taps.put(numbers(tap));
            data.put("destinations", destinations).put("attacks", taps);
            if (!files.edit().putString(name, data.toString()).commit()) throw new IllegalStateException();
            status.setText("Hunt salva com " + points.size() + " destinos.");
        } catch (Exception error) { status.setText("Não foi possível salvar a Hunt."); }
    }

    private void load() {
        if (!editable()) return;
        removePicker();
        List<String> names = new ArrayList<>(files.getAll().keySet());
        Collections.sort(names);
        if (names.isEmpty()) { status.setText("Nenhuma Hunt salva."); return; }
        showDialog(new AlertDialog.Builder(service).setTitle("Carregar Hunt")
                .setItems(names.toArray(new String[0]), (d, i) -> restore(names.get(i)))
                .setNegativeButton("Cancelar", null));
    }

    private void restore(String name) {
        markerCalibration++;
        try {
            JSONObject data = new JSONObject(files.getString(name, ""));
            JSONArray crop = data.getJSONArray("region"), marker = data.getJSONArray("marker");
            Region saved = new Region(crop.getInt(0), crop.getInt(1), crop.getInt(2),
                    crop.getInt(3), crop.getInt(4), crop.getInt(5));
            List<Destination> loaded = new ArrayList<>();
            List<long[]> loadedTaps = new ArrayList<>();
            JSONArray destinations = data.getJSONArray("destinations"), taps = data.getJSONArray("attacks");
            for (int i = 0; i < destinations.length(); i++) {
                JSONObject point = destinations.getJSONObject(i);
                JSONArray xy = point.getJSONArray("xy"), terrain = point.getJSONArray("terrain");
                long[][] patches = new long[terrain.length()][];
                for (int j = 0; j < patches.length; j++) {
                    JSONArray patch = terrain.getJSONArray(j);
                    patches[j] = new long[]{patch.getInt(0), patch.getInt(1), patch.getLong(2)};
                }
                loaded.add(new Destination(xy.getInt(0), xy.getInt(1), patches));
            }
            for (int i = 0; i < taps.length(); i++) {
                JSONArray tap = taps.getJSONArray(i);
                loadedTaps.add(new long[]{tap.getInt(0), tap.getInt(1), tap.getLong(2)});
            }
            target = data.getString("target");
            markerX = marker.getInt(0); markerY = marker.getInt(1); markerMask = marker.getInt(2);
            points.clear(); points.addAll(loaded);
            attacks.clear(); attacks.addAll(loadedTaps);
            region = saved; ScreenCaptureService.huntRegion = saved;
            status.setText("Hunt carregada com " + points.size() + " destinos.");
            attackStatus.setText(attacks.size() + " toques de ataque carregados.");
        } catch (Exception error) { status.setText("Não foi possível carregar a Hunt."); }
    }

    void close() {
        if (panel == null) return;
        driving = attacking = recording = cyclingPoke = targetingBattle = calibratingBattle = false;
        pokeDraft = null;
        loadPokeBar();
        main.removeCallbacksAndMessages(null);
        if (dialog != null) dialog.dismiss();
        removePicker();
        window.removeViewImmediate(panel); panel = null;
        ScreenCaptureService.huntRegion = null; ScreenCaptureService.huntFrame = null;
        ScreenCaptureService.battleRegion = null; ScreenCaptureService.battleFrame = null;
    }
}
