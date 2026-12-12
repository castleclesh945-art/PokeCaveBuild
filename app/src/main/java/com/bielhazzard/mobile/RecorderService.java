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
import java.util.ArrayList;

public final class RecorderService extends AccessibilityService {
    static RecorderService connected;
    private enum Mode { IDLE, RECORDING, PLAYING, AT_STAND }
    private static final int TOUCH_FLAGS = WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
            | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN;
    // Safety interlock: recorded screen gestures are not map-aware navigation.
    // Keep autonomous playback disabled until localization and terrain are validated.
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ArrayList<Float> points = new ArrayList<>();
    private WindowManager windows;
    private View capture;
    private WindowManager.LayoutParams captureParams;
    private LinearLayout controls;
    private TextView status;
    private String statusMessage = "";
    private final Runnable captureMonitor = new Runnable() {
        @Override public void run() {
            if (controls == null || status == null) return;
            renderStatus();
            main.postDelayed(this, 1000);
        }
    };
    private Button record, stand, play, stop, calibrate;
    private LinearLayout rehearsalControls;
    private Hunts hunts;
    private String nextName = "";
    private String draftName = "";
    private Mode mode = Mode.IDLE;
    private Route route, draft;
    private long startedAt, previousAt;
    private int epoch, cursor;
    private boolean finger, sending;

    @Override public void onServiceConnected() {
        windows = (WindowManager) getSystemService(WINDOW_SERVICE);
        hunts = new Hunts(this);
        route = hunts.selectedRoute();
        connected = this;
    }

    void setNextName(String value) { nextName = value; }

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
        stand = button(buttons, "Stand", v -> markStand());
        play = button(buttons, "Rodar", v -> beginPlayback());
        calibrate = button(buttons, "Calibrar", v -> label(ScreenCaptureService.calibrateMinimap()));
        stop = button(buttons, "Parar", v -> finish("Parado."));
        button(buttons, "Fechar", v -> { finish("Parado."); removeControls(); });
        controls.addView(buttons);
        rehearsalControls = new LinearLayout(this);
        button(rehearsalControls, "Traçar SQM", v -> showRehearsal("trace"));
        button(rehearsalControls, "Marcar SQM", v -> showRehearsal("stand"));
        button(rehearsalControls, "Simular", v -> showRehearsal("simulate"));
        controls.addView(rehearsalControls);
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
        statusMessage = message;
        renderStatus();
        record.setEnabled(mode == Mode.IDLE);
        calibrate.setEnabled(mode == Mode.IDLE);
        rehearsalControls.setVisibility(mode == Mode.IDLE ? View.VISIBLE : View.GONE);
        stand.setEnabled(mode == Mode.RECORDING);
        // Do not present an enabled "Rodar" control while autonomous navigation is interlocked.
        play.setEnabled(false);
        play.setText("Navegação bloqueada");
        stop.setEnabled(mode != Mode.IDLE);
    }

    private void showRehearsal(String action) {
        String result = ScreenCaptureService.rehearse(action);
        label(ScreenCaptureService.rehearsalStatus.equals(result) ? "" : result);
    }

    private void renderStatus() {
        if (status == null) return;
        ScreenCaptureService.Frame frame = ScreenCaptureService.latestFrame;
        ScreenCaptureService.MotionSnapshot motion = ScreenCaptureService.latestMotion;
        ScreenCaptureService.MinimapSnapshot minimap = ScreenCaptureService.latestMinimap;
        String visual = ScreenCaptureService.captureStatus;
        if (frame != null) visual += " · tela " + frame.width + "x" + frame.height;
        if (frame != null && !captureIsFresh()) visual += " · frames desatualizados";
        if (frame != null && frame.minimapCandidate != null) visual += " · recorte experimental do minimapa";
        if (motion != null) {
            if (!snapshotIsFresh(motion.timestampNanos)) {
                visual += " · movimento geral desatualizado";
            } else {
                visual += motion.valid ? " · tela " + motion.dx + "," + motion.dy
                        + " (" + Math.round(motion.confidence * 100) + "%)"
                        : " · movimento geral sem confiança";
            }
        }
        if (minimap != null) {
            if (!snapshotIsFresh(minimap.timestampNanos)) {
                visual += " · leitura do minimapa desatualizada";
            } else {
                MinimapMotionEstimator.Estimate scroll = minimap.update.motion;
                if (scroll != null && scroll.valid) {
                    visual += " · mapa " + scroll.mapDxPixels + "," + scroll.mapDyPixels
                            + " px (" + Math.round(scroll.confidence * 100) + "%)";
                }
                if (minimap.update.accepted) {
                    visual += " · posição relativa " + minimap.update.playerX + ","
                            + minimap.update.playerY + " SQM";
                }
                visual += " · " + minimap.update.message;
            }
        }
        String rehearsal = ScreenCaptureService.rehearsalStatus;
        String headline = statusMessage.isEmpty() ? rehearsal : statusMessage;
        status.setText(headline.isEmpty() ? visual : headline + "\n" + visual);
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

    private void beginRecord() {
        if (mode != Mode.IDLE) return;
        String target = foreground();
        if (target.isEmpty() || target.equals(getPackageName()) || target.equals("com.android.settings")) {
            label("Abra o jogo antes de gravar.");
            return;
        }
        Point size = displaySize();
        draft = new Route(target, size.x, size.y, rotation());
        draftName = nextName;
        nextName = "";
        previousAt = SystemClock.uptimeMillis();
        mode = Mode.RECORDING;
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
                previousAt = SystemClock.uptimeMillis();
                sending = false;
                if (draft.steps.size() >= Route.LIMIT) {
                    finish("Limite atingido.");
                    return;
                }
                captureParams.flags = TOUCH_FLAGS;
                windows.updateViewLayout(capture, captureParams);
                label(draft.steps.size() + " passos gravados.");
            });
        }, 48);
    }

    private void markStand() {
        if (mode != Mode.RECORDING || sending || finger || !inTarget(draft)) return;
        if (draft.steps.size() >= Route.LIMIT) return;
        long now = SystemClock.uptimeMillis();
        draft.steps.add(new Route.Step(Math.min(120000L, now - previousAt), 0, new float[0]));
        previousAt = now;
        label("Stand marcado.");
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

    private boolean automationReady() {
        // Re-enable only after live minimap localization and terrain classification are validated.
        return false;
    }

    private void beginPlayback() {
        if (mode != Mode.IDLE && mode != Mode.AT_STAND) return;
        if (!automationReady()) {
            label("Reprodução automática bloqueada: localização por SQM e reconhecimento de terreno ainda não foram validados.");
            return;
        }
        if (!captureIsFresh()) {
            label("Reprodução bloqueada: ative a captura visual e mantenha frames atualizados.");
            return;
        }
        if (mode == Mode.IDLE) route = hunts.selectedRoute();
        if (route == null) return;
        if (!inTarget(route)) {
            label("Volte ao jogo em que a rota foi gravada.");
            return;
        }
        if (!layoutMatches(route)) {
            label("Use a orientação e a resolução da gravação.");
            return;
        }
        if (mode == Mode.IDLE) cursor = 0;
        mode = Mode.PLAYING;
        int run = ++epoch;
        label("Reproduzindo.");
        next(run);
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
        main.postDelayed(() -> {
            if (epoch != run || mode != Mode.PLAYING) return;
            if (!inTarget(route) || !layoutMatches(route)) {
                finish("Rota parada: o jogo saiu da tela ou girou.");
                return;
            }
            if (!captureIsFresh()) {
                finish("Rota parada: captura visual interrompida ou sem frames recentes.");
                return;
            }
            cursor++;
            if (step.duration == 0) {
                mode = Mode.AT_STAND;
                label("Stand detectado na gravação. Confirme a posição e toque em Continuar.");
                return;
            }
            inject(step, run, () -> next(run));
        }, step.wait);
    }

    private void inject(Route.Step step, int run, Runnable completed) {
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
                if (epoch == run) finish("Android cancelou o gesto.");
            }
        }, main);
        if (!accepted) finish("Android recusou o gesto.");
    }

    private void finish(String message) {
        epoch++;
        main.removeCallbacksAndMessages(null);
        Mode previous = mode;
        mode = Mode.IDLE;
        finger = sending = false;
        points.clear();
        if (capture != null) {
            windows.removeViewImmediate(capture);
            capture = null;
        }
        if (previous == Mode.RECORDING && draft != null && draft.hasGestures()) {
            try {
                String name = hunts.save(draft, draftName);
                route = draft;
                message += " \"" + name + "\" salva.";
            } catch (Exception error) {
                message += " Falha ao salvar a nova hunt.";
            }
        }
        draft = null;
        label(message);
    }

    private void removeControls() {
        if (controls == null) return;
        windows.removeViewImmediate(controls);
        controls = null;
    }

    @Override public void onAccessibilityEvent(AccessibilityEvent event) {
        if (mode == Mode.IDLE || event == null) return;
        if (event.getEventType() == AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED) {
            final int run = epoch;
            main.postDelayed(() -> {
                if (epoch != run || mode == Mode.IDLE) return;
                Route current = mode == Mode.RECORDING ? draft : route;
                if (!inTarget(current)) finish("Parado: o jogo saiu da tela.");
            }, 120);
        }
    }

    @Override public void onInterrupt() { finish("Serviço interrompido."); }
    @Override public void onDestroy() {
        if (connected == this) connected = null;
        finish("Serviço desligado.");
        removeControls();
        super.onDestroy();
    }
}
