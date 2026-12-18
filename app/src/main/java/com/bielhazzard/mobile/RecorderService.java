package com.bielhazzard.mobile;

import android.accessibilityservice.AccessibilityService;
import android.accessibilityservice.GestureDescription;
import android.graphics.Color;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Point;
import android.graphics.drawable.GradientDrawable;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.view.accessibility.AccessibilityEvent;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import com.bielhazzard.mobile.nav.MinimapMotionEstimator;
import com.bielhazzard.mobile.nav.RecordedRouteRecovery;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.HashSet;

public final class RecorderService extends AccessibilityService {
    static RecorderService connected;
    static volatile String foregroundPackage = "";
    private enum Mode { IDLE, RECORDING, PLAYING, RECOVERING, BINDING, DRIVING, CALIBRATING }
    private static final int TOUCH_FLAGS = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
            | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayList<Float> points = new ArrayList<>();
    private WindowManager windows;
    private HuntPanel huntPanel;
    private View capture;
    private WindowManager.LayoutParams captureParams;
    private LinearLayout controls;
    private TextView status;
    private String statusMessage = "";
    private boolean showingCalibration;
    private android.app.AlertDialog sqmDialog;
    private boolean automaticAttempted;
    private final Runnable captureMonitor = new Runnable() {
        @Override public void run() {
            if (controls == null || status == null) return;
            if ((mode == Mode.PLAYING || mode == Mode.RECOVERING)
                    && (!inTarget(route) || !layoutMatches(route))) {
                finish("Reprodução interrompida: o jogo saiu da tela ou mudou de orientação.");
                return;
            }
            if (mode == Mode.IDLE) foregroundPackage = foreground();
            checkAutomaticCalibration();
            renderStatus();
            main.postDelayed(this, 250);
        }
    };
    static volatile boolean recordingSqmFrames;
    private final Runnable recordedPositionMonitor = new Runnable() {
        @Override public void run() {
            if (mode != Mode.RECORDING) return;
            observeRecordedPosition();
            main.postDelayed(this, 16);
        }
    };
    private Button record, stand, play, stop, calibrate, destination, currentDestination;
    private boolean recordAfterMapCalibration;
    private boolean markingMapDestination;
    private boolean recoveringMapDestination;
    private LinearLayout rehearsalControls;
    private Hunts hunts;
    private String nextName = "";
    private String draftName = "";
    private Mode mode = Mode.IDLE;
    private Route route, draft, directionLayout;
    private final float[][] directions = new float[4][];
    private static final String[] DIRECTION_NAMES = {"norte", "leste", "sul", "oeste"};
    private int directionToBind;
    private long startedAt, previousAt;
    private int epoch, cursor;
    private boolean finger, sending;
    // Coordinate readings are accepted only after two distinct, fresh visual frames.
    private static final int UNKNOWN_SQM = Integer.MIN_VALUE;
    private long recordFrameNanos, recordConfirmedAt;
    private int visualCandidateX = UNKNOWN_SQM, visualCandidateY = UNKNOWN_SQM, candidateCount;
    private int recordedX = UNKNOWN_SQM, recordedY = UNKNOWN_SQM, recordedMoves, movesSinceStand;
    private int pendingGestureIndex = -1;
    private boolean recordedPositionReliable, pendingAutomaticStand;
    private boolean automaticRecordingStands = true;
    private int pendingStandX, pendingStandY;
    private int recoveryIndex = -1, recoveryTries;
    private RecordedRouteRecovery.Cell recoveryLast, recoveryExpected, recoveryGoal;
    private long recoveryCommandAt, recoveryStartedAt, recoveryLastFrameNanos, awaitingPositionSince;
    private int recoveryStationaryFrames;
    private final Set<String> recoveryBlockedEdges = new HashSet<>();


    @Override public void onServiceConnected() {
        windows = (WindowManager) getSystemService(WINDOW_SERVICE);
        hunts = new Hunts(this);
        route = hunts.selectedRoute();
        foregroundPackage = foreground();
        connected = this;
    }

    void setNextName(String value) { nextName = value; }

    void showHuntControls() {
        if (windows == null || mode != Mode.IDLE) return;
        removeControls();
        if (huntPanel == null) huntPanel = new HuntPanel(this, windows);
        huntPanel.show();
    }

    String huntForeground() { return foreground(); }
    Point huntDisplay() { return displaySize(); }

    void showControls() {
        if (windows == null || mode != Mode.IDLE) return;
        route = hunts.selectedRoute();
        if (controls == null) createControls();
        if (route == null) label("Abra o jogo e toque em Gravar.");
        else label(route.steps.size() + " passos salvos.");
    }

    private void createControls() {
        controls = new LinearLayout(this);
        controls.setOrientation(LinearLayout.VERTICAL);
        controls.setPadding(dp(5), dp(3), dp(5), dp(3));
        GradientDrawable bg = new GradientDrawable();
        bg.setColor(0xff091b2d);
        bg.setCornerRadius(dp(10));
        controls.setBackground(bg);
        LinearLayout buttons = new LinearLayout(this);
        record = button(buttons, "Gravar", v -> beginRecord());
        stand = button(buttons, "Stand SQM", v -> markStand());
        play = button(buttons, "Start", v -> beginPlayback());
        calibrate = button(buttons, "Calibrar", v -> calibrate(false));
        stop = button(buttons, "Parar", v -> finish(mode == Mode.DRIVING ? "Rota SQM parada." : "Parado."));
        button(buttons, "Fechar", v -> { finish("Parado."); removeControls(); });
        controls.addView(buttons);
        android.widget.CheckBox autoStand = new android.widget.CheckBox(this);
        autoStand.setText("Stand automático a cada 4 SQMs");
        autoStand.setTextColor(0xffd9e9f5);
        autoStand.setChecked(getSharedPreferences("settings", MODE_PRIVATE).getBoolean("automatic_recording_stands", true));
        autoStand.setEnabled(mode == Mode.IDLE);
        autoStand.setOnCheckedChangeListener((v, checked) -> getSharedPreferences("settings", MODE_PRIVATE).edit().putBoolean("automatic_recording_stands", checked).apply());
        controls.addView(autoStand);
        LinearLayout destinationControls = new LinearLayout(this);
        destination = button(destinationControls, "Marcar destino no mapa", v -> markMapDestination());
        currentDestination = button(destinationControls, "Marcar SQM atual", v -> markCurrentDestination());
        controls.addView(destinationControls);
        rehearsalControls = new LinearLayout(this);
        button(rehearsalControls, "Traçar SQM", v -> showRehearsal("trace"));
        button(rehearsalControls, "Stand SQM", v -> showRehearsal("stand"));
        button(rehearsalControls, "Simular", v -> showRehearsal("simulate"));
        controls.addView(rehearsalControls);
        LinearLayout drivingControls = new LinearLayout(this);
        button(drivingControls, "Calibrar Cena", v -> calibrate(true));
        button(drivingControls, "Direções", v -> bindDirections());
        button(drivingControls, "Rodar SQM", v -> startDriving());
        button(drivingControls, "Rotas SQM", v -> showSqmRoutes());
        rehearsalControls.addView(drivingControls);
        status = new TextView(this);
        status.setTextColor(0xffb9e6ff);
        status.setTextSize(11);
        status.setPadding(dp(5), 0, dp(5), dp(4));
        status.setMaxLines(4);
        controls.addView(status);
        WindowManager.LayoutParams params = overlay(WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.WRAP_CONTENT,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL);
        params.gravity = Gravity.TOP | Gravity.START;
        windows.addView(controls, params);
        main.removeCallbacks(captureMonitor);
        main.post(captureMonitor);
    }

    private void showSqmRoutes() {
        if (mode != Mode.IDLE || sqmDialog != null) return;
        String[] options = {"Salvar rota SQM", "Abrir rota SQM"};
        showSqmDialog(new android.app.AlertDialog.Builder(this)
                .setTitle("Rotas SQM").setItems(options, (dialog, option) -> {
                    dialog.dismiss();
                    main.post(() -> {
                        if (option == 0) showSqmSave();
                        else showSqmOpen();
                    });
                }));
    }

    private void showSqmSave() {
        android.widget.EditText name = new android.widget.EditText(this);
        name.setSingleLine(true);
        name.setHint("Nome da rota");
        name.setFilters(new android.text.InputFilter[]{new android.text.InputFilter.LengthFilter(60)});
        showSqmDialog(new android.app.AlertDialog.Builder(this).setTitle("Salvar rota SQM")
                .setView(name).setNegativeButton("Cancelar", null)
                .setPositiveButton("Salvar", (dialog, button) ->
                        label(ScreenCaptureService.saveNamedSqmRoute(name.getText().toString()))));
    }

    private void showSqmOpen() {
        String[] routes = ScreenCaptureService.namedSqmRoutes();
        if (routes.length == 0) {
            label("Nenhuma rota SQM salva para este jogo e orientação.");
            return;
        }
        showSqmDialog(new android.app.AlertDialog.Builder(this).setTitle("Abrir rota SQM")
                .setItems(routes, (dialog, item) -> label(ScreenCaptureService.openNamedSqmRoute(routes[item]))));
    }

    private void showSqmDialog(android.app.AlertDialog.Builder builder) {
        if (controls == null || mode != Mode.IDLE) return;
        android.app.AlertDialog dialog = builder.create();
        sqmDialog = dialog;
        dialog.setOnDismissListener(ignored -> {
            if (sqmDialog == dialog) sqmDialog = null;
        });
        dialog.getWindow().setType(WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY);
        dialog.show();
    }

    private Button button(LinearLayout row, String text, View.OnClickListener action) {
        Button b = new Button(this);
        b.setAllCaps(false);
        b.setText(text);
        b.setTextSize(11);
        b.setMinWidth(0);
        b.setMinimumWidth(0);
        b.setPadding(dp(6), 0, dp(6), 0);
        b.setMinHeight(dp(38));
        b.setMinimumHeight(dp(38));
        b.setOnClickListener(action);
        row.addView(b, new LinearLayout.LayoutParams(LinearLayout.LayoutParams.WRAP_CONTENT, dp(38)));
        return b;
    }

    private WindowManager.LayoutParams overlay(int width, int height, int flags) {
        return new WindowManager.LayoutParams(width, height, WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
                flags, PixelFormat.TRANSLUCENT);
    }

    private int dp(int n) { return Math.round(n * getResources().getDisplayMetrics().density); }

    private void label(String message) {
        if (controls == null) return;
        showingCalibration = false;
        statusMessage = message;
        renderStatus();
        record.setEnabled(mode == Mode.IDLE);
        calibrate.setEnabled(mode == Mode.IDLE);
        rehearsalControls.setVisibility(mode == Mode.IDLE ? View.VISIBLE : View.GONE);
        stand.setEnabled(mode == Mode.RECORDING);
        destination.setVisibility(mode == Mode.IDLE || mode == Mode.RECORDING ? View.VISIBLE : View.GONE);
        currentDestination.setVisibility(mode == Mode.RECORDING ? View.VISIBLE : View.GONE);
        play.setEnabled(mode == Mode.IDLE);
        stop.setText(mode == Mode.DRIVING ? "Parar SQM" : "Parar");
        stop.setEnabled(mode != Mode.IDLE);
    }

    private void calibrate(boolean fromScene) {
        ScreenCaptureService.calibrate(fromScene);
        showingCalibration = true;
        renderStatus();
    }

    private void showRehearsal(String action) {
        String result = ScreenCaptureService.rehearse(action);
        label(ScreenCaptureService.rehearsalStatus.equals(result) ? "" : result);
    }

    private void renderStatus() {
        if (status == null) return;
        ScreenCaptureService.Frame frame = ScreenCaptureService.latestFrame;
        ScreenCaptureService.MinimapSnapshot minimap = ScreenCaptureService.latestMinimap;
        String visual = ScreenCaptureService.captureStatus;
        if (frame != null) visual += " · tela " + frame.width + "x" + frame.height;
        if (frame != null && !captureIsFresh()) visual += " · frames desatualizados";
        if (frame != null && frame.minimapCandidate != null) visual += frame.scene ? " · leitura pela cena" : " · leitura pelo minimapa";
        if (minimap != null) {
            if (!snapshotIsFresh(minimap.timestampNanos)) {
                visual += " · leitura do minimapa desatualizada";
            } else {
                MinimapMotionEstimator.Estimate scroll = minimap.update.motion;
                if (scroll != null && scroll.valid) {
                    visual += " · deslocamento " + scroll.mapDxPixels + "," + scroll.mapDyPixels
                            + " px (" + Math.round(scroll.confidence * 100) + "%)";
                }
                if (minimap.update.accepted) {
                    visual += " · posição relativa " + minimap.update.playerX + ","
                            + minimap.update.playerY + " SQM";
                }
                visual += frame != null && frame.scene && frame.minimapCandidate == null
                        ? " · Cena indisponível." : " · " + minimap.update.message;
            }
        }
        String rehearsal = ScreenCaptureService.rehearsalStatus;
        String headline = showingCalibration ? ScreenCaptureService.calibrationStatus
                : statusMessage.isEmpty() ? rehearsal : statusMessage;
        String text = headline.isEmpty() ? visual : headline + "\n" + visual;
        if (!text.contentEquals(status.getText())) status.setText(text);
    }

    private String foreground() {
        for (AccessibilityWindowInfo window : getWindows()) {
            if (window.getType() != AccessibilityWindowInfo.TYPE_APPLICATION
                    || !(window.isActive() || window.isFocused())) continue;
            AccessibilityNodeInfo root = window.getRoot();
            if (root != null && root.getPackageName() != null) return root.getPackageName().toString();
        }
        AccessibilityNodeInfo root = getRootInActiveWindow();
        return root == null || root.getPackageName() == null ? "" : root.getPackageName().toString();
    }

    private boolean inTarget(Route current) {
        return current != null && current.target.equals(foreground());
    }

    @SuppressWarnings("deprecation")
    private Point displaySize() {
        Point p = new Point();
        windows.getDefaultDisplay().getRealSize(p);
        return p;
    }

    @SuppressWarnings("deprecation")
    private int rotation() { return windows.getDefaultDisplay().getRotation(); }

    private boolean layoutMatches(Route current) {
        Point size = displaySize();
        return size.x == current.width && size.y == current.height && rotation() == current.rotation;
    }

    private void bindDirections() {
        if (mode != Mode.IDLE) return;
        String target = foreground();
        if (target.isEmpty() || target.equals(getPackageName()) || target.equals("com.android.settings")) {
            label("Abra o jogo antes de configurar as direções.");
            return;
        }
        String selected = getSharedPreferences("settings", MODE_PRIVATE).getString("capture_game", "");
        if (!selected.isEmpty() && !selected.equals(target)) {
            label("Abra o jogo selecionado para configurar as direções.");
            return;
        }
        Point size = displaySize();
        directionLayout = new Route(target, size.x, size.y, rotation());
        directionToBind = 0;
        mode = Mode.BINDING;
        epoch++;
        capture = new View(this);
        capture.setOnTouchListener((v, event) -> {
            if (event.getActionMasked() != MotionEvent.ACTION_UP) return true;
            if (!inTarget(directionLayout) || !layoutMatches(directionLayout)) {
                finish("Configuração interrompida: o jogo saiu da tela ou girou.");
                return true;
            }
            float x = event.getRawX(), y = event.getRawY();
            if (!(x >= 0 && x < directionLayout.width && y >= 0 && y < directionLayout.height)) {
                label("Toque em " + DIRECTION_NAMES[directionToBind] + " dentro da área do jogo.");
                return true;
            }
            int separation = dp(8);
            for (int prior = 0; prior < directionToBind; prior++) {
                float dx = x - directions[prior][0], dy = y - directions[prior][1];
                if (dx * dx + dy * dy < separation * separation) {
                    label("Esse controle já foi marcado. Toque em " + DIRECTION_NAMES[directionToBind] + ".");
                    return true;
                }
            }
            directions[directionToBind++] = new float[]{x, y};
            if (directionToBind == directions.length) {
                for (float[] point : directions) directionLayout.steps.add(new Route.Step(0, 40, point));
                try {
                    getSharedPreferences("settings", MODE_PRIVATE).edit()
                            .putString("directions_" + target, directionLayout.encode()).apply();
                    automaticAttempted = false;
                    finish("Direções salvas para o jogo e esta orientação.");
                } catch (org.json.JSONException error) {
                    finish("Direções configuradas nesta sessão.");
                }
            }
            else label("Toque no botão de movimento para " + DIRECTION_NAMES[directionToBind] + ".");
            return true;
        });
        main.removeCallbacks(captureMonitor);
        windows.removeViewImmediate(controls);
        windows.addView(capture, overlay(-1, -1, TOUCH_FLAGS));
        createControls();
        label("Toque no botão de movimento para norte.");
    }

    private void loadDirections(String target) {
        if (directionLayout != null && directionToBind == directions.length
                && target.equals(directionLayout.target) && layoutMatches(directionLayout)) return;
        try {
            String saved = getSharedPreferences("settings", MODE_PRIVATE)
                    .getString("directions_" + target, "");
            if (saved.isEmpty()) return;
            Route layout = Route.decode(saved);
            if (!target.equals(layout.target) || !layoutMatches(layout)
                    || layout.steps.size() != directions.length) return;
            for (Route.Step step : layout.steps) if (step.xy.length != 2) return;
            for (int i = 0; i < directions.length; i++) directions[i] = layout.steps.get(i).xy;
            directionLayout = layout;
            directionToBind = directions.length;
        } catch (org.json.JSONException invalidProfile) {
            // An invalid profile can be replaced through Direções.
        }
    }

    private void markMapDestination() {
        if (mode == Mode.RECORDING) {
            if (sending || finger) return;
            if (!ScreenCaptureService.minimapCalibrated()) {
                label("Use Marcar SQM atual ou encerre a gravação para calibrar o minimapa automaticamente.");
                return;
            }
            markingMapDestination = true;
            label("Toque no SQM desejado dentro do minimapa.");
            return;
        }
        if (mode != Mode.IDLE) return;
        if (!ScreenCaptureService.minimapCalibrated()) {
            if (!captureIsFresh()) {
                label("Ative a captura com o jogo aberto para calibrar o minimapa automaticamente.");
                return;
            }
            loadDirections(foreground());
            if (directionToBind != directions.length || !inTarget(directionLayout)
                    || !layoutMatches(directionLayout)) {
                label("Configure Direções uma vez para o app calibrar o minimapa automaticamente.");
                return;
            }
            recordAfterMapCalibration = true;
            automaticAttempted = true;
            ScreenCaptureService.cancelAutomaticCalibration();
            startAutomaticCalibration(false);
            return;
        }
        beginRecord();
        if (mode == Mode.RECORDING) markMapDestination();
    }

    private void markCurrentDestination() {
        if (mode != Mode.RECORDING || sending || finger || !inTarget(draft)
                || draft.steps.size() >= Route.LIMIT) return;
        observeRecordedPosition();
        if (!recordedPositionReliable || recordConfirmedAt == 0
                || !ScreenCaptureService.confirmRecordedStand(recordedX, recordedY)) {
            label("Aguardando reconhecer o SQM atual para marcar o destino.");
            return;
        }
        markingMapDestination = false;
        long now = SystemClock.uptimeMillis();
        Route.Step step = new Route.Step(Math.max(0L, Math.min(120000L, now - previousAt)),
                0, new float[0]).atSqm(recordedX, recordedY, false);
        step.mapDestination = true;
        draft.steps.add(step);
        previousAt = now;
        label("Destino fixo marcado no SQM atual.");
    }

    private void checkAutomaticCalibration() {
        if (mode != Mode.IDLE || showingCalibration || sqmDialog != null) return;
        android.content.SharedPreferences settings = getSharedPreferences("settings", MODE_PRIVATE);
        String target = settings.getString("capture_game", "");
        if (target.isEmpty() || !target.equals(foregroundPackage)) {
            automaticAttempted = false;
            return;
        }
        if (!settings.getBoolean("automatic_calibration", true) || automaticAttempted
                || !captureIsFresh() || ScreenCaptureService.calibrationPhase() != 0) return;
        loadDirections(target);
        if (directionToBind != directions.length || !inTarget(directionLayout)
                || !layoutMatches(directionLayout)) return;
        automaticAttempted = true;
        startAutomaticCalibration(false);
    }

    private void startAutomaticCalibration(boolean fromScene) {
        mode = Mode.CALIBRATING;
        int run = ++epoch;
        label("Calibração automática em andamento. Mantenha o personagem em área livre.");
        ScreenCaptureService.calibrate(fromScene);
        waitForCalibration(run, fromScene, 1, SystemClock.uptimeMillis() + 5000);
    }

    private void waitForCalibration(int run, boolean fromScene, int phase, long deadline) {
        if (epoch != run || mode != Mode.CALIBRATING) return;
        if (!inTarget(directionLayout) || !layoutMatches(directionLayout)) {
            finish("Calibração automática interrompida: o jogo saiu da tela ou girou.");
            return;
        }
        if (ScreenCaptureService.calibrationPhase() != phase) {
            if (SystemClock.uptimeMillis() >= deadline) {
                if (!fromScene && !recordAfterMapCalibration) {
                    ScreenCaptureService.cancelAutomaticCalibration();
                    startAutomaticCalibration(true);
                    return;
                }
                finish("Calibração automática não concluída. " + ScreenCaptureService.calibrationStatus);
            } else {
                main.postDelayed(() -> waitForCalibration(run, fromScene, phase, deadline), 100);
            }
            return;
        }
        if (phase == 4) {
            boolean startMapRecording = recordAfterMapCalibration;
            finish("Escala calibrada automaticamente. Pode traçar a rota em SQMs.");
            if (startMapRecording) {
                beginRecord();
                if (mode == Mode.RECORDING) markMapDestination();
            }
        } else if (phase == 2) {
            ScreenCaptureService.calibrate(fromScene);
            waitForCalibration(run, fromScene, 3, SystemClock.uptimeMillis() + 5000);
        } else {
            float[] point = directions[phase == 1 ? 1 : 2];
            if (touchesControls(point)) {
                finish("Calibração parada: um dos controles de movimento está sob o painel.");
                return;
            }
            inject(new Route.Step(0, 40, point), run, () -> main.postDelayed(() -> {
                if (epoch != run || mode != Mode.CALIBRATING) return;
                ScreenCaptureService.calibrate(fromScene);
                waitForCalibration(run, fromScene, phase + 1, SystemClock.uptimeMillis() + 5000);
            }, 450));
        }
    }

    private boolean touchesControls(float[] point) {
        int[] location = new int[2];
        controls.getLocationOnScreen(location);
        return point[0] >= location[0] && point[0] < location[0] + controls.getWidth()
                && point[1] >= location[1] && point[1] < location[1] + controls.getHeight();
    }

    private void startDriving() {
        if (mode != Mode.IDLE) return;
        loadDirections(foreground());
        if (directionToBind != directions.length || !inTarget(directionLayout)
                || !layoutMatches(directionLayout)) {
            label("Configure as direções no jogo e mantenha a mesma orientação.");
            return;
        }
        if (!ScreenCaptureService.startDriving()) {
            label(ScreenCaptureService.rehearsalStatus);
            return;
        }
        mode = Mode.DRIVING;
        int run = ++epoch;
        label("");
        drive(run);
    }

    private void drive(int run) {
        if (mode != Mode.DRIVING || epoch != run) return;
        foregroundPackage = foreground();
        if (directionLayout == null || !directionLayout.target.equals(foregroundPackage)
                || !layoutMatches(directionLayout) || !captureIsFresh()) {
            label("Rota SQM ativa. Aguardando jogo, orientação e captura.");
            main.postDelayed(() -> drive(run), 250);
            return;
        }
        if (!sending && !ScreenCaptureService.drive(direction -> {
            float[] point = directions[direction];
            if (touchesControls(point)) return false;
            sending = true;
            return inject(new Route.Step(0, 40, point), run, () -> sending = false);
        })) {
            if (epoch != run) return;
            if (!ScreenCaptureService.startDriving()) {
                label(ScreenCaptureService.rehearsalStatus);
                main.postDelayed(() -> drive(run), 250);
                return;
            }
        }
        if (!statusMessage.isEmpty()) label("");
        main.postDelayed(() -> drive(run), 20);
    }

    private void beginRecord() {
        if (mode != Mode.IDLE) return;
        String target = foreground();
        if (target.isEmpty() || target.equals(getPackageName()) || target.equals("com.android.settings")) {
            label("Abra o jogo antes de gravar.");
            return;
        }
        Point size = displaySize();
        draft = new Route(target, size.x, size.y, rotation());
        recordFrameNanos = recordConfirmedAt = 0L;
        visualCandidateX = visualCandidateY = recordedX = recordedY = UNKNOWN_SQM;
        candidateCount = recordedMoves = movesSinceStand = 0;
        automaticRecordingStands = getSharedPreferences("settings", MODE_PRIVATE).getBoolean("automatic_recording_stands", true);
        recordedPositionReliable = pendingAutomaticStand = false;
        pendingGestureIndex = -1;
        draftName = nextName;
        nextName = "";
        previousAt = SystemClock.uptimeMillis();
        mode = Mode.RECORDING;
        ScreenCaptureService.clearRecordingFrames();
        recordingSqmFrames = true;
        main.post(recordedPositionMonitor);
        epoch++;
        capture = new View(this);
        capture.setBackgroundColor(Color.TRANSPARENT);
        capture.setOnTouchListener((v, event) -> recordTouch(event));
        captureParams = overlay(-1, -1, TOUCH_FLAGS);
        // Put the controls above the capture surface.
        main.removeCallbacks(captureMonitor);
        windows.removeViewImmediate(controls);
        controls = null;
        windows.addView(capture, captureParams);
        createControls();
        label("Gravando. Solte o dedo antes do próximo gesto.");
    }

    private boolean recordTouch(MotionEvent event) {
        if (mode != Mode.RECORDING || sending) return true;
        if (!inTarget(draft) || !layoutMatches(draft)) {
            finish("Gravação encerrada: o jogo saiu da tela ou girou.");
            return true;
        }
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN:
                points.clear();
                startedAt = SystemClock.uptimeMillis();
                finger = true;
                sample(event);
                break;
            case MotionEvent.ACTION_MOVE:
                if (finger && event.getPointerCount() == 1) sample(event);
                break;
            case MotionEvent.ACTION_POINTER_DOWN:
            case MotionEvent.ACTION_CANCEL:
                finger = false;
                points.clear();
                label("Use um dedo por gesto.");
                break;
            case MotionEvent.ACTION_UP:
                if (finger) {
                    sample(event);
                    finishTouch();
                }
                break;
            default:
                break;
        }
        return true;
    }

    private void sample(MotionEvent event) {
        if (points.size() >= 800) return;
        points.add(Math.max(0, Math.min(draft.width - 1, event.getRawX())));
        points.add(Math.max(0, Math.min(draft.height - 1, event.getRawY())));
    }

    private void finishTouch() {
        finger = false;
        long duration = Math.max(32L, Math.min(8000L, SystemClock.uptimeMillis() - startedAt));
        float[] path = new float[points.size()];
        for (int i = 0; i < path.length; i++) path[i] = points.get(i);
        points.clear();
        Route.Step step = new Route.Step(Math.max(0L, Math.min(120000L, startedAt - previousAt)), duration, path);
        if (markingMapDestination) {
            markingMapDestination = false;
            int[] cell = ScreenCaptureService.mapCellAt(path[0], path[1], draft.width, draft.height);
            if (cell == null) {
                label("Toque fora do minimapa reconhecido ou posição visual indisponível. Tente marcar de novo.");
                return;
            }
            step.atSqm(cell[0], cell[1], false);
            step.mapDestination = true;
        }
        int run = epoch;
        sending = true;
        captureParams.flags = TOUCH_FLAGS | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE;
        windows.updateViewLayout(capture, captureParams);
        main.postDelayed(() -> {
            if (epoch != run || mode != Mode.RECORDING) return;
            if (!inTarget(draft) || !layoutMatches(draft)) {
                finish("Gravação encerrada: o jogo saiu da tela ou girou.");
                return;
            }
            inject(step, run, () -> {
                draft.steps.add(step);
                pendingGestureIndex = step.mapDestination ? -1 : draft.steps.size() - 1;
                previousAt = SystemClock.uptimeMillis();
                sending = false;
                if (draft.steps.size() >= Route.LIMIT) {
                    finish("Limite atingido.");
                    return;
                }
                captureParams.flags = TOUCH_FLAGS;
                windows.updateViewLayout(capture, captureParams);
                if (pendingAutomaticStand) flushAutomaticStand();
                label(draft.steps.size() + " ações; " + recordedMoves + " SQMs confirmados.");
            });
        }, 48);
    }

    private void markStand() {
        if (mode != Mode.RECORDING || sending || finger || !inTarget(draft)) return;
        if (draft.steps.size() >= Route.LIMIT) return;
        if (!appendRecordedStand(false))
            label("Stand não marcado: calibre a captura e aguarde uma posição SQM visual estável.");
    }

    /**
     * Share the calibrated visual tracker used by Traçar SQM with classic Gravar.
     * Do not turn clicks, injected gestures, or missing frames into fake SQM steps.
     */
    private void observeRecordedPosition() {
        if (mode != Mode.RECORDING || draft == null) return;
        if (!captureIsFresh()) {
            recordedPositionReliable = false;
            recordConfirmedAt = 0L;
            candidateCount = 0;
            ScreenCaptureService.clearRecordingFrames();
            return;
        }
        ScreenCaptureService.MinimapSnapshot snapshot;
        while ((snapshot = ScreenCaptureService.pollRecordingFrame()) != null)
            observeRecordedFrame(snapshot);
    }

    private void observeRecordedFrame(ScreenCaptureService.MinimapSnapshot snapshot) {
        if (!snapshotIsFresh(snapshot.timestampNanos) || snapshot.update == null
                || !snapshot.update.accepted || snapshot.update.confidence < 0.90) {
            recordedPositionReliable = false;
            recordConfirmedAt = 0L;
            candidateCount = 0;
            return;
        }
        if (snapshot.timestampNanos <= recordFrameNanos) return;
        recordFrameNanos = snapshot.timestampNanos;
        int x = snapshot.update.playerX, y = snapshot.update.playerY;
        if (x != visualCandidateX || y != visualCandidateY) {
            visualCandidateX = x;
            visualCandidateY = y;
            candidateCount = 1;
            return;
        }
        if (++candidateCount < 2) return;
        long now = SystemClock.elapsedRealtime();
        if (recordedX == UNKNOWN_SQM) {
            recordedX = x;
            recordedY = y;
            recordedPositionReliable = true;
            recordConfirmedAt = now;
            draft.setOrigin(x, y);
            return;
        }
        if (recordedX == x && recordedY == y) {
            recordedPositionReliable = true;
            recordConfirmedAt = now;
            if (pendingAutomaticStand && !finger && !sending) flushAutomaticStand();
            return;
        }
        RecordedRouteRecovery.Cell before = new RecordedRouteRecovery.Cell(recordedX, recordedY);
        RecordedRouteRecovery.Cell after = new RecordedRouteRecovery.Cell(x, y);
        if (!RecordedRouteRecovery.adjacent(before, after)) {
            // A frame gap is not proof the character walked through intervening tiles.
            recordedX = x;
            recordedY = y;
            recordedPositionReliable = false;
            recordConfirmedAt = 0L;
            pendingGestureIndex = -1;
            label("Salto na leitura X/Y: aguardando estabilizar a posição, sem contar SQMs.");
            return;
        }
        if (!recordedPositionReliable) {
            recordedPositionReliable = true;
            recordConfirmedAt = now;
            recordedX = x;
            recordedY = y;
            return;
        }
        draft.confirmEdge(recordedX, recordedY, x, y);
        recordedX = x;
        recordedY = y;
        recordConfirmedAt = now;
        recordedMoves++;
        movesSinceStand++;
        if (pendingGestureIndex >= 0 && pendingGestureIndex < draft.steps.size()) {
            Route.Step action = draft.steps.get(pendingGestureIndex);
            if (action.duration != 0) action.atSqm(x, y, false);
            pendingGestureIndex = -1;
        }
        if (automaticRecordingStands && movesSinceStand >= 4) {
            pendingStandX = x;
            pendingStandY = y;
            pendingAutomaticStand = true;
            if (!finger && !sending) flushAutomaticStand();
        }
    }

    private void flushAutomaticStand() {
        if (!pendingAutomaticStand || mode != Mode.RECORDING || draft == null) return;
        if (recordedX != pendingStandX || recordedY != pendingStandY
                || !recordedPositionReliable || !captureIsFresh()) return;
        if (appendRecordedStand(true)) pendingAutomaticStand = false;
    }

    private boolean appendRecordedStand(boolean automatic) {
        if (draft == null || draft.steps.size() >= Route.LIMIT
                || recordedX == UNKNOWN_SQM || !recordedPositionReliable
                || recordConfirmedAt == 0L
                || SystemClock.elapsedRealtime() - recordConfirmedAt > 1500L
                || !ScreenCaptureService.confirmRecordedStand(recordedX, recordedY))
            return false;
        long now = SystemClock.uptimeMillis();
        long wait = automatic ? 0L : Math.max(0L, Math.min(120000L, now - previousAt));
        draft.steps.add(new Route.Step(wait, 0, new float[0])
                .atSqm(recordedX, recordedY, automatic));
        if (!automatic) previousAt = now;
        movesSinceStand = 0;
        label((automatic ? "Stand SQM automático" : "Stand SQM manual")
                + " registrado: X=" + recordedX + " Y=" + recordedY
                + ", gesto " + draft.steps.size() + ".");
        return true;
    }

    private boolean captureIsFresh() {
        long frameAt = ScreenCaptureService.latestFrameAtMillis;
        return "Captura ativa".equals(ScreenCaptureService.captureStatus)
                && frameAt > 0L && SystemClock.elapsedRealtime() - frameAt <= 2000L;
    }

    private boolean snapshotIsFresh(long timestampNanos) {
        long age = System.nanoTime() - timestampNanos;
        return timestampNanos > 0L && age >= 0L && age <= 1_500_000_000L;
    }

    private RecordedRouteRecovery.Cell confirmedPlaybackPosition() {
        if (!captureIsFresh()) return null;
        ScreenCaptureService.MinimapSnapshot snapshot = ScreenCaptureService.latestMinimap;
        if (snapshot == null || !snapshotIsFresh(snapshot.timestampNanos)
                || !snapshot.update.accepted || snapshot.update.confidence < 0.90) return null;
        return new RecordedRouteRecovery.Cell(
                snapshot.update.playerX, snapshot.update.playerY);
    }

    private List<RecordedRouteRecovery.Checkpoint> recordedCheckpoints() {
        List<RecordedRouteRecovery.Checkpoint> result = new ArrayList<>();
        for (int i = 0; i < route.steps.size(); i++) {
            Route.Step step = route.steps.get(i);
            if (step.duration == 0 && !step.mapDestination && step.hasSqm())
                result.add(new RecordedRouteRecovery.Checkpoint(i, step.sqmX, step.sqmY));
        }
        if (result.isEmpty() && route.hasOrigin)
            result.add(new RecordedRouteRecovery.Checkpoint(-1, route.originX, route.originY));
        return result;
    }

    private void beginPlayback() {
        if (mode != Mode.IDLE) return;
        route = hunts.selectedRoute();
        if (route == null || !route.hasGestures()) {
            label("Selecione uma hunt gravada em Minhas hunts.");
            return;
        }
        if (!inTarget(route)) {
            label("Volte ao jogo em que a rota foi gravada.");
            return;
        }
        if (!layoutMatches(route)) {
            label("Use a orientação e a resolução da gravação.");
            return;
        }
        foregroundPackage = foreground();
        if (route.visualReference != null && !ScreenCaptureService.openHuntReference(route)) {
            label("Ative a captura na mesma orientação para abrir a referência visual da hunt.");
            return;
        }
        cursor = 0;
        awaitingPositionSince = 0L;
        recoveryIndex = -1;
        recoveryBlockedEdges.clear();
        mode = Mode.PLAYING;
        int run = ++epoch;
        label("Reproduzindo gestos, com verificação visual de SQM quando disponível.");
        next(run);
    }

    /** Never dispatch a recorded action after a missing or inconsistent position. */
    private boolean playbackLocationReady(int run) {
        if (!route.hasOrigin && recordedCheckpoints().isEmpty()) return true;
        RecordedRouteRecovery.Cell current = confirmedPlaybackPosition();
        if (current == null) {
            long now = SystemClock.elapsedRealtime();
            if (awaitingPositionSince == 0L) awaitingPositionSince = now;
            if (now - awaitingPositionSince > 12000L) {
                finish("Cavebot parada: posição visual SQM indisponível por 12 segundos.");
            } else {
                label("Reprodução pausada: recuperando leitura visual X/Y.");
                main.postDelayed(() -> next(run), 180);
            }
            return false;
        }
        awaitingPositionSince = 0L;
        RecordedRouteRecovery.Cell expected = null;
        if (cursor == 0 && route.hasOrigin)
            expected = new RecordedRouteRecovery.Cell(route.originX, route.originY);
        else if (cursor > 0 && cursor - 1 < route.steps.size()) {
            Route.Step previous = route.steps.get(cursor - 1);
            if (previous.hasSqm())
                expected = new RecordedRouteRecovery.Cell(previous.sqmX, previous.sqmY);
        }
        if (expected != null && !current.equals(expected)) {
            startRecordedRecovery(run, current);
            return false;
        }
        return true;
    }

    private void next(int run) {
        if (epoch != run || mode != Mode.PLAYING) return;
        if (cursor >= route.steps.size()) {
            if (!getSharedPreferences("settings", MODE_PRIVATE).getBoolean("loop", false)) {
                finish("Rota concluída.");
                return;
            }
            cursor = 0;
            main.postDelayed(() -> next(run), 200);
            return;
        }
        Route.Step step = route.steps.get(cursor);
        if (!step.mapDestination && !playbackLocationReady(run)) return;
        main.postDelayed(() -> {
            if (epoch != run || mode != Mode.PLAYING) return;
            if (!inTarget(route) || !layoutMatches(route)) {
                finish("Rota parada: o jogo saiu da tela ou girou.");
                return;
            }
            // Location can change during the recorded wait; check again before input.
            if (step.mapDestination) {
                playMapDestination(run, step);
                return;
            }
            if (!playbackLocationReady(run)) return;
            if (step.duration == 0 && step.hasSqm()) {
                RecordedRouteRecovery.Cell current = confirmedPlaybackPosition();
                if (current == null || current.x != step.sqmX || current.y != step.sqmY) {
                    if (current == null) {
                        main.postDelayed(() -> next(run), 180);
                    } else {
                        startRecordedRecovery(run, current);
                    }
                    return;
                }
            }
            cursor++;
            if (step.duration == 0) {
                label("Stand conferido visualmente. Próxima ação " + (cursor + 1) + ".");
                next(run);
                return;
            }
            if (touchesControls(step.xy)) {
                finish("Rota parada: gesto começa sobre o painel flutuante.");
                return;
            }
            inject(step, run, () -> {
                if (step.hasSqm())
                    main.postDelayed(() -> confirmReplayStep(run, step,
                            SystemClock.elapsedRealtime() + 1800L), 180);
                else next(run);
            });
        }, step.wait);
    }

    private void playMapDestination(int run, Route.Step step) {
        if (epoch != run || mode != Mode.PLAYING) return;
        if (!inTarget(route) || !layoutMatches(route)) {
            finish("Destino pausado: o jogo saiu da tela ou mudou de orientação.");
            return;
        }
        RecordedRouteRecovery.Cell current = confirmedPlaybackPosition();
        if (current == null) {
            long now = SystemClock.elapsedRealtime();
            if (awaitingPositionSince == 0L) awaitingPositionSince = now;
            if (now - awaitingPositionSince >= 12000L)
                finish("A posição SQM é necessária para executar o destino no mapa.");
            else main.postDelayed(() -> playMapDestination(run, step), 150);
            return;
        }
        awaitingPositionSince = 0L;
        if (current.x == step.sqmX && current.y == step.sqmY) {
            cursor++;
            next(run);
            return;
        }
        float[] point = ScreenCaptureService.mapScreenPoint(step.sqmX, step.sqmY, route.width, route.height);
        if (point == null || touchesControls(point)) {
            startRecordedRecovery(run, current, step);
            return;
        }
        label("Indo ao destino SQM marcado no mapa.");
        inject(new Route.Step(0, 40, point), run,
                () -> awaitMapDestination(run, step, SystemClock.elapsedRealtime() + 8000));
    }

    private void awaitMapDestination(int run, Route.Step step, long deadline) {
        if (epoch != run || mode != Mode.PLAYING) return;
        RecordedRouteRecovery.Cell current = confirmedPlaybackPosition();
        if (current != null && current.x == step.sqmX && current.y == step.sqmY) {
            cursor++;
            next(run);
        } else if (SystemClock.elapsedRealtime() < deadline) {
            main.postDelayed(() -> awaitMapDestination(run, step, deadline), 100);
        } else if (current != null) {
            startRecordedRecovery(run, current, step);
        } else {
            finish("Destino SQM não confirmado pela captura.");
        }
    }

    private void confirmReplayStep(int run, Route.Step expected, long deadline) {
        if (epoch != run || mode != Mode.PLAYING) return;
        RecordedRouteRecovery.Cell current = confirmedPlaybackPosition();
        if (current != null && current.x == expected.sqmX && current.y == expected.sqmY) {
            next(run);
        } else if (SystemClock.elapsedRealtime() < deadline) {
            main.postDelayed(() -> confirmReplayStep(run, expected, deadline), 150);
        } else if (current != null) {
            startRecordedRecovery(run, current);
        } else {
            // No further gesture may be dispatched without a new player position.
            awaitingPositionSince = SystemClock.elapsedRealtime();
            label("Movimento não confirmado; aguardando recuperar posição SQM.");
            main.postDelayed(() -> next(run), 200);
        }
    }

    private void startRecordedRecovery(int run, RecordedRouteRecovery.Cell current) {
        startRecordedRecovery(run, current, null);
    }

    private void startRecordedRecovery(int run, RecordedRouteRecovery.Cell current, Route.Step destinationStep) {
        if (epoch != run || mode != Mode.PLAYING) return;
        if (route.confirmedEdges.isEmpty() || (destinationStep == null && recordedCheckpoints().isEmpty())) {
            finish("Desvio confirmado, mas a hunt não tem Stands e conexões SQM verificadas.");
            return;
        }
        loadDirections(route.target);
        if (directionLayout == null || !inTarget(directionLayout)
                || !layoutMatches(directionLayout) || directionToBind != directions.length) {
            finish("Recuperação SQM exige os quatro controles de Direções configurados.");
            return;
        }
        for (float[] point : directions) {
            if (point == null || touchesControls(point)) {
                finish("Recuperação parada: controle direcional sem calibração ou sob painel.");
                return;
            }
        }
        recoveryBlockedEdges.clear();
        recoveringMapDestination = destinationStep != null;
        if (recoveringMapDestination) {
            recoveryIndex = cursor;
            recoveryGoal = new RecordedRouteRecovery.Cell(destinationStep.sqmX, destinationStep.sqmY);
        } else {
            RecordedRouteRecovery.Choice found = RecordedRouteRecovery.choose(
                    current, recordedCheckpoints(), route.confirmedEdges, cursor, recoveryBlockedEdges);
            if (found == null) {
                finish("Desvio: nenhum Stand SQM acessível pela rota visual já confirmada.");
                return;
            }
            recoveryIndex = found.actionIndex;
            recoveryGoal = found.path.get(found.path.size() - 1);
        }
        mode = Mode.RECOVERING;
        recoveryLast = recoveryExpected = null;
        recoveryStationaryFrames = recoveryTries = 0;
        recoveryLastFrameNanos = 0L;
        recoveryStartedAt = SystemClock.elapsedRealtime();
        label("Gravação pausada. Retornando ao Stand da ação " + (recoveryIndex + 1) + ".");
        main.postDelayed(() -> driveRecordedRecovery(run), 100);
    }

    private void driveRecordedRecovery(int run) {
        if (epoch != run || mode != Mode.RECOVERING) return;
        if (!inTarget(route) || !layoutMatches(route)) {
            finish("Recuperação interrompida: a tela do jogo mudou.");
            return;
        }
        long now = SystemClock.elapsedRealtime();
        if (now - recoveryStartedAt > 45000L) {
            finish("Recuperação SQM encerrada: sem chegar ao Stand em 45 segundos.");
            return;
        }
        RecordedRouteRecovery.Cell current = confirmedPlaybackPosition();
        if (current == null) {
            label("Comandos pausados: aguardando posição visual confiável.");
            main.postDelayed(() -> driveRecordedRecovery(run), 180);
            return;
        }
        if (recoveryExpected != null) {
            if (current.equals(recoveryExpected)) {
                recoveryLast = recoveryExpected = null;
                recoveryTries = 0;
            } else if (current.equals(recoveryLast) && now - recoveryCommandAt < 1500L) {
                main.postDelayed(() -> driveRecordedRecovery(run), 170);
                return;
            } else {
                recoveryBlockedEdges.add(RecordedRouteRecovery.edgeKey(recoveryLast, recoveryExpected));
                recoveryLast = recoveryExpected = null;
                if (++recoveryTries >= 6) {
                    finish("Recuperação SQM interrompida: movimentos recusados ou obstáculos.");
                    return;
                }
            }
        }
        if (current.equals(recoveryGoal)) {
            ScreenCaptureService.MinimapSnapshot snapshot = ScreenCaptureService.latestMinimap;
            if (snapshot != null && snapshot.timestampNanos > recoveryLastFrameNanos) {
                recoveryLastFrameNanos = snapshot.timestampNanos;
                recoveryStationaryFrames++;
            }
            if (recoveryStationaryFrames >= 2) {
                int resumed = recoveryIndex + 1;
                recoveryIndex = -1;
                recoveryGoal = null;
                cursor = resumed;
                awaitingPositionSince = 0L;
                mode = Mode.PLAYING;
                label("Stand confirmado em X=" + current.x + ", Y=" + current.y
                        + ". Retomando gesto " + (cursor + 1) + ", sem repetir gestos antigos.");
                main.postDelayed(() -> next(run), 150);
            } else {
                main.postDelayed(() -> driveRecordedRecovery(run), 160);
            }
            return;
        }
        recoveryStationaryFrames = 0;
        List<RecordedRouteRecovery.Cell> path = RecordedRouteRecovery.path(
                current, recoveryGoal, route.confirmedEdges, recoveryBlockedEdges);
        if (path.size() < 2) {
            if (recoveringMapDestination) {
                finish("Sem caminho confirmado até o destino SQM fixo.");
                return;
            }
            RecordedRouteRecovery.Choice alternative = RecordedRouteRecovery.choose(
                    current, recordedCheckpoints(), route.confirmedEdges, cursor,
                    recoveryBlockedEdges);
            if (alternative == null) {
                finish("Recuperação parada: todos os caminhos confirmados estão bloqueados.");
                return;
            }
            recoveryIndex = alternative.actionIndex;
            recoveryGoal = alternative.path.get(alternative.path.size()-1);
            main.postDelayed(() -> driveRecordedRecovery(run), 100);
            return;
        }
        RecordedRouteRecovery.Cell nextCell = path.get(1);
        int direction = nextCell.y < current.y ? 0 : nextCell.x > current.x ? 1
                : nextCell.y > current.y ? 2 : 3;
        float[] point = directions[direction];
        if (touchesControls(point)) {
            finish("Controle de movimento bloqueado pelo painel.");
            return;
        }
        recoveryLast = current;
        recoveryExpected = nextCell;
        recoveryCommandAt = now;
        inject(new Route.Step(0, 55, point), run,
                () -> main.postDelayed(() -> driveRecordedRecovery(run), 170));
    }

    private boolean inject(Route.Step step, int run, Runnable completed) {
        Path path = new Path();
        path.moveTo(step.xy[0], step.xy[1]);
        for (int i = 2; i < step.xy.length; i += 2) path.lineTo(step.xy[i], step.xy[i + 1]);
        GestureDescription action = new GestureDescription.Builder()
                .addStroke(new GestureDescription.StrokeDescription(path, 0, step.duration)).build();
        boolean accepted = dispatchGesture(action, new GestureResultCallback() {
            @Override public void onCompleted(GestureDescription gesture) {
                if (epoch == run) completed.run();
            }
            @Override public void onCancelled(GestureDescription gesture) {
                if (epoch != run) return;
                if (mode == Mode.DRIVING) {
                    sending = false;
                    ScreenCaptureService.stopDriving();
                } else {
                    finish("Android cancelou o gesto.");
                }
            }
        }, main);
        if (!accepted) {
            if (mode == Mode.DRIVING) sending = false;
            else finish("Android recusou o gesto.");
        }
        return accepted;
    }

    private void finish(String message) {
        epoch++;
        main.removeCallbacksAndMessages(null);
        Mode previous = mode;
        markingMapDestination = false;
        recordAfterMapCalibration = false;
        recoveringMapDestination = false;
        if (previous == Mode.RECORDING) {
            recordingSqmFrames = false;
            ScreenCaptureService.clearRecordingFrames();
        }
        if (previous == Mode.DRIVING) ScreenCaptureService.stopDriving();
        if (previous == Mode.PLAYING || previous == Mode.RECOVERING)
            ScreenCaptureService.closeHuntReference();
        if (previous == Mode.CALIBRATING) ScreenCaptureService.cancelAutomaticCalibration();
        mode = Mode.IDLE;
        finger = sending = false;
        points.clear();
        if (capture != null) {
            windows.removeViewImmediate(capture);
            capture = null;
        }
        if (previous == Mode.RECORDING && draft != null && draft.hasGestures()) {
            try {
                if (draft.hasOrigin) draft.visualReference = ScreenCaptureService.snapshotHuntReference();
                String name = hunts.save(draft, draftName);
                route = draft;
                message += " \"" + name + "\" salva.";
            } catch (Exception error) {
                message += " Falha ao salvar a nova hunt.";
            }
        }
        draft = null;
        label(message);
        if (controls != null) main.post(captureMonitor);
    }

    private void removeControls() {
        if (controls == null) return;
        windows.removeViewImmediate(controls);
        controls = null;
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        if (event == null || event.getEventType() != AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) return;
        foregroundPackage = foreground();
        if (mode != Mode.IDLE) {
            final int run = epoch;
            main.postDelayed(() -> {
                if (epoch != run || mode == Mode.IDLE) return;
                Route current = mode == Mode.RECORDING ? draft
                        : (mode == Mode.BINDING || mode == Mode.DRIVING || mode == Mode.CALIBRATING) ? directionLayout : route;
                if (!inTarget(current)) finish("Parado: o jogo saiu da tela.");
            }, 120);
        }
    }

    @Override public void onInterrupt() {
        if (huntPanel != null) huntPanel.close();
        finish("Serviço interrompido.");
    }
    @Override public void onDestroy() {
        if (huntPanel != null) huntPanel.close();
        if (sqmDialog != null) sqmDialog.dismiss();
        if (connected == this) {
            connected = null;
            foregroundPackage = "";
        }
        finish("Serviço desligado.");
        removeControls();
        super.onDestroy();
    }
}
