package com.bielhazzard.mobile;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.PixelFormat;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.Image;
import android.media.ImageReader;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.IBinder;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.WindowManager;

import java.nio.ByteBuffer;
import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import android.util.AtomicFile;
import com.bielhazzard.mobile.nav.MinimapRegion;
import com.bielhazzard.mobile.nav.MinimapNavigationPipeline;
import com.bielhazzard.mobile.nav.MinimapScaleCalibration;

/**
 * User-consented, on-device screen capture. Minimap pixels are converted to grayscale
 * and kept only in process memory; no screenshots are written to disk or sent
 * over the network.
 */
public final class ScreenCaptureService extends Service {
    private static final String CHANNEL = "biel_screen_capture";
    private static final int NOTIFICATION_ID = 7402;
    private static volatile ScreenCaptureService activeService;
    public static volatile Frame latestFrame;
    private static final long MIN_MINIMAP_INTERVAL_NANOS = 80_000_000L;
    private static final long RECORDING_MINIMAP_INTERVAL_NANOS = 33_000_000L;
    private static final int RECORDING_FRAME_BUFFER_SIZE = 16;
    private static final java.util.ArrayDeque<MinimapSnapshot> recordingFrames = new java.util.ArrayDeque<>();

    static void clearRecordingFrames() {
        synchronized (recordingFrames) {
            recordingFrames.clear();
        }
    }

    static MinimapSnapshot pollRecordingFrame() {
        synchronized (recordingFrames) {
            return recordingFrames.pollFirst();
        }
    }

    public static volatile MinimapSnapshot latestMinimap;
    static volatile HuntPanel.Region huntRegion;
    static volatile HuntPanel.Frame huntFrame;
    static volatile HuntPanel.Region sceneFeatureRegion, lootHeaderRegion, lootSlotRegion;
    static volatile HuntPanel.Frame sceneFeatureFrame, lootHeaderFrame, lootSlotFrame;
    static volatile HuntPanel.Region battleRegion;
    static volatile HuntPanel.Frame battleFrame;
    static volatile String rehearsalStatus = "";
    static volatile String calibrationStatus = "";
    public static volatile String captureStatus = "Captura desligada";
    public static volatile long latestFrameAtMillis;
    private MinimapNavigationPipeline navigationPipeline = newNavigationPipeline();
    private long lastMinimapAt;
    private boolean sceneTracking;
    private String loadedSqmProfile;
    private MinimapNavigationPipeline previousHuntPipeline;
    private boolean previousHuntScene;
    private HandlerThread worker;
    private Handler handler;
    private MediaProjection projection;
    private MediaProjection.Callback projectionCallback;
    private VirtualDisplay display;
    private ImageReader reader;
    private int captureWidth, captureHeight, captureDensity, captureRotation;
    private DisplayManager displayManager;
    private DisplayManager.DisplayListener displayListener;
    private boolean calibrationQueued;
    private final Runnable calibrationTimeout = () -> {
        synchronized (ScreenCaptureService.this) {
            calibrationQueued = false;
            calibrationStatus = navigationPipeline.awaitingCalibrationMotion()
                    ? "O jogo não mostrou o passo na captura. Confira se o personagem realmente andou 1 SQM."
                    : "A captura não entregou um quadro novo. Reinicie a captura visual se persistir.";
        }
    };
    private final Runnable firstFrameTimeout = () -> {
        synchronized (ScreenCaptureService.this) {
            if (latestFrame == null && projection != null) {
                captureStatus = "Captura sem quadros. Confira a autorização do Android.";
                Log.w("BielScreenCapture", "Nenhum quadro válido recebido após iniciar a captura.");
            }
        }
    };

    @Override public void onCreate() {
        super.onCreate();
        worker = new HandlerThread("BielScreenFrames");
        worker.start();
        handler = new Handler(worker.getLooper());
        createChannel();
        activeService = this;
    }

    @Override public synchronized int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || !intent.hasExtra("resultCode") || !intent.hasExtra("projectionData")) {
            stopSelf();
            return START_NOT_STICKY;
        }
        Notification notification = buildNotification();
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION);
        } else {
            startForeground(NOTIFICATION_ID, notification);
        }
        captureStatus = "Iniciando captura...";
        // Release any prior session before accepting a fresh user consent result.
        releaseProjectionSession();
        // A new MediaProjection session must never reuse a previous frame pair.
        try {
            int resultCode = intent.getIntExtra("resultCode", 0);
            Intent data;
            if (Build.VERSION.SDK_INT >= 33) {
                data = intent.getParcelableExtra("projectionData", Intent.class);
            } else {
                data = intent.getParcelableExtra("projectionData");
            }
            if (data == null) throw new IllegalStateException("Dados da autorização de captura ausentes.");
            MediaProjectionManager manager = (MediaProjectionManager)getSystemService(Context.MEDIA_PROJECTION_SERVICE);
            sceneTracking = false;
            loadedSqmProfile = null;
            projection = manager.getMediaProjection(resultCode, data);
            if (projection == null) throw new IllegalStateException("Permissão de captura não concedida.");
            projectionCallback = new MediaProjection.Callback() {
                @Override public void onStop() {
                    synchronized (ScreenCaptureService.this) {
                        if (projectionCallback != this) return;
                        releaseProjectionSession();
                        captureStatus = "Captura interrompida pelo Android.";
                        stopSelf(startId);
                    }
                }
            };
            projection.registerCallback(projectionCallback, handler);
            startReader();
            registerDisplayListener();
            captureStatus = "Captura ativa; aguardando primeiro frame";
            handler.removeCallbacks(firstFrameTimeout);
            handler.postDelayed(firstFrameTimeout, 8000L);
        } catch (Throwable error) {
            captureStatus = "Falha: " + error.getClass().getSimpleName();
            Log.e("BielScreenCapture", "Não foi possível iniciar a captura visual", error);
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private void startReader() {
        DisplayMetrics metrics = readDisplayMetrics();
        captureWidth = metrics.widthPixels;
        captureHeight = metrics.heightPixels;
        captureDensity = metrics.densityDpi;
        captureRotation = readDisplayRotation();
        if (captureWidth <= 0 || captureHeight <= 0 || captureDensity <= 0) {
            throw new IllegalStateException("Dimensões da tela inválidas.");
        }
        reader = createReader(captureWidth, captureHeight);
        display = projection.createVirtualDisplay("BielHazzardCapture", captureWidth,
                captureHeight, captureDensity, DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR,
                reader.getSurface(), null, handler);
        if (display == null) throw new IllegalStateException("Android não criou a tela virtual de captura.");
    }

    private DisplayMetrics readDisplayMetrics() {
        DisplayMetrics metrics = new DisplayMetrics();
        WindowManager wm = (WindowManager)getSystemService(WINDOW_SERVICE);
        wm.getDefaultDisplay().getRealMetrics(metrics);
        return metrics;
    }

    private int readDisplayRotation() {
        WindowManager wm = (WindowManager)getSystemService(WINDOW_SERVICE);
        return wm.getDefaultDisplay().getRotation();
    }

    private ImageReader createReader(int width, int height) {
        ImageReader next = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 3);
        next.setOnImageAvailableListener(this::onImageAvailable, handler);
        return next;
    }

    private synchronized void onImageAvailable(ImageReader source) {
        Image image = null;
        try {
            // Ignore callbacks queued by a reader that has already been replaced.
            if (source != reader) return;
            if (readDisplayRotation() != captureRotation) {
                refreshCaptureDisplay();
                return;
            }
            image = source.acquireLatestImage();
            if (image == null) return;
            String target = getSharedPreferences("settings", MODE_PRIVATE).getString("capture_game", "");
            if (!target.isEmpty() && !target.equals(RecorderService.foregroundPackage)) {
                if (latestFrame != null || calibrationQueued) invalidateFrames();
                loadedSqmProfile = null;
                captureStatus = "Aguardando o jogo selecionado.";
                return;
            }
            long sampledAt = System.nanoTime();
            long interval = RecorderService.recordingSqmFrames
                    ? RECORDING_MINIMAP_INTERVAL_NANOS : MIN_MINIMAP_INTERVAL_NANOS;
            if (lastMinimapAt != 0 && sampledAt - lastMinimapAt < interval) return;
            restoreSqmRoute(target);
            Frame frame = convert(image, sampledAt);
            if (frame == null) {
                invalidateFrames();
                captureStatus = "Quadro inválido. Aguardando nova leitura.";
            } else {
                latestFrame = frame;
                latestFrameAtMillis = android.os.SystemClock.elapsedRealtime();
                handler.removeCallbacks(firstFrameTimeout);
                captureStatus = "Captura ativa";
                lastMinimapAt = sampledAt;
                if (huntRegion == null) updateMinimap(frame);
                if (calibrationQueued) completeCalibration(frame);
            }
        } catch (RuntimeException error) {
            invalidateFrames();
            captureStatus = "Falha ao ler a captura. Aguardando nova leitura.";
            Log.w("BielScreenCapture", "Frame descartado durante atualização da captura.", error);
        } finally {
            if (image != null) image.close();
        }
    }

    private void registerDisplayListener() {
        displayManager = (DisplayManager)getSystemService(Context.DISPLAY_SERVICE);
        if (displayManager == null) return;
        displayListener = new DisplayManager.DisplayListener() {
            @Override public void onDisplayAdded(int displayId) { }
            @Override public void onDisplayRemoved(int displayId) { }
            @Override public void onDisplayChanged(int displayId) {
                if (displayId == android.view.Display.DEFAULT_DISPLAY) refreshCaptureDisplay();
            }
        };
        displayManager.registerDisplayListener(displayListener, handler);
    }

    private synchronized void refreshCaptureDisplay() {
        if (projection == null || display == null || reader == null) return;
        DisplayMetrics metrics = readDisplayMetrics();
        int width = metrics.widthPixels, height = metrics.heightPixels, density = metrics.densityDpi;
        int rotation = readDisplayRotation();
        if (width <= 0 || height <= 0 || density <= 0) {
            releaseProjectionSession();
            captureStatus = "Dimensões da tela inválidas.";
            stopSelf();
            return;
        }
        if (width == captureWidth && height == captureHeight
                && density == captureDensity && rotation == captureRotation) return;
        ImageReader replacement = null;
        try {
            // Clear all motion history: frames from different geometries must never be matched.
            captureStatus = "Atualizando captura após mudança de tela...";
            invalidateFrames();
            replacement = createReader(width, height);
            ImageReader oldReader = reader;
            display.resize(width, height, density);
            display.setSurface(replacement.getSurface());
            reader = replacement;
            captureWidth = width;
            captureHeight = height;
            captureDensity = density;
            captureRotation = rotation;
            if (oldReader != null) {
                oldReader.setOnImageAvailableListener(null, null);
                oldReader.close();
            }
            captureStatus = "Captura redimensionada; aguardando primeiro frame";
            handler.removeCallbacks(firstFrameTimeout);
            handler.postDelayed(firstFrameTimeout, 8000L);
        } catch (RuntimeException error) {
            if (replacement != null && replacement != reader) {
                replacement.setOnImageAvailableListener(null, null);
                replacement.close();
            }
            captureStatus = "Falha ao redimensionar captura: " + error.getClass().getSimpleName();
            Log.e("BielScreenCapture", "Não foi possível atualizar a captura após mudança de tela.", error);
            // Fail closed instead of continuing with stale dimensions or motion.
            stopSelf();
        }
    }

    private Frame convert(Image image, long sampledAt) {
        Image.Plane[] planes = image.getPlanes();
        if (planes.length == 0) return null;
        Image.Plane plane = planes[0];
        ByteBuffer buffer = plane.getBuffer().duplicate();
        int base = buffer.position();
        int pixelStride = plane.getPixelStride(), rowStride = plane.getRowStride();
        android.graphics.Rect crop = image.getCropRect();
        int left = crop.left, top = crop.top;
        int width = crop.width(), height = crop.height();
        if (pixelStride < 3 || rowStride <= 0 || width <= 0 || height <= 0) return null;
        MinimapRegion.PixelReader pixels = (x, y) -> {
            long offset = base + ((long) y + top) * rowStride + ((long) x + left) * pixelStride;
            if (offset < base || offset + 2 >= buffer.limit()) return -1;
            int index = (int) offset;
            int r = buffer.get(index) & 255;
            int g = buffer.get(index + 1) & 255;
            int b = buffer.get(index + 2) & 255;
            return (77 * r + 150 * g + 29 * b) >> 8;
        };
        HuntPanel.Region feature = sceneFeatureRegion, header = lootHeaderRegion, slot = lootSlotRegion;
        if (feature != null) sceneFeatureFrame = readRegion(feature, width, height, sampledAt, pixels, false);
        if (header != null) lootHeaderFrame = readRegion(header, width, height, sampledAt, pixels, false);
        if (slot != null) lootSlotFrame = readRegion(slot, width, height, sampledAt, pixels, false);
        HuntPanel.Region battle = battleRegion;
        if (battle != null) battleFrame = readRegion(battle, width, height, sampledAt, pixels, false);
        HuntPanel.Region selected = huntRegion;
        if (selected != null) {
            huntFrame = readRegion(selected, width, height, sampledAt, pixels, true);
            // The fixed-destination mode reads its own rectangle.
            return new Frame(width, height, sampledAt, null, false);
        }
        MinimapRegion.Crop region = sceneTracking ? MinimapRegion.isolateScene(width, height, pixels)
                : MinimapRegion.isolate(width, height, pixels);
        return new Frame(width, height, sampledAt, region, sceneTracking);
    }

    private static HuntPanel.Frame readRegion(HuntPanel.Region region, int width, int height,
                                               long sampledAt, MinimapRegion.PixelReader pixels,
                                               boolean requireContrast) {
        long error = Math.abs((long) width * region.screenH - (long) height * region.screenW);
        if (error > Math.max(width, height)) return null;
        byte[] values = new byte[region.w * region.h];
        int low = 255, high = 0;
        for (int y = 0; y < region.h; y++) for (int x = 0; x < region.w; x++) {
            int value = pixels.grayscaleAt((region.x+x)*width/region.screenW, (region.y+y)*height/region.screenH);
            if (value < 0) return null;
            values[y*region.w+x] = (byte) value;
            low = Math.min(low, value); high = Math.max(high, value);
        }
        return !requireContrast || high - low >= 12 ? new HuntPanel.Frame(region, values, sampledAt) : null;
    }

    private void createChannel() {
        if (Build.VERSION.SDK_INT >= 26) {
            NotificationChannel channel = new NotificationChannel(CHANNEL, "Captura da tela",
                    NotificationManager.IMPORTANCE_LOW);
            channel.setDescription("Captura local usada pela navegação do Biel Hazzard Mobile.");
            ((NotificationManager)getSystemService(NOTIFICATION_SERVICE)).createNotificationChannel(channel);
        }
    }

    private Notification buildNotification() {
        Notification.Builder builder = Build.VERSION.SDK_INT >= 26
                ? new Notification.Builder(this, CHANNEL) : new Notification.Builder(this);
        return builder.setSmallIcon(android.R.drawable.ic_menu_camera)
                .setContentTitle("Biel Hazzard Mobile")
                .setContentText("Analisando a tela localmente enquanto a captura estiver ativa.")
                .setOngoing(true).build();
    }

    static void calibrate(boolean fromScene) {
        ScreenCaptureService service = activeService;
        if (service == null) {
            calibrationStatus = "Ative a captura visual primeiro.";
            return;
        }
        synchronized (service) {
            if (service.projection == null) {
                calibrationStatus = "Ative a captura visual primeiro.";
                return;
            }
            if (service.sceneTracking != fromScene) {
                service.sceneTracking = fromScene;
                service.invalidateFrames();
            }
            if (!service.calibrationQueued) service.queueCalibration();
        }
    }

    static int calibrationPhase() {
        ScreenCaptureService service = activeService;
        return service == null ? 0 : service.navigationPipeline.calibrationPhase();
    }

    static void cancelAutomaticCalibration() {
        ScreenCaptureService service = activeService;
        if (service == null) return;
        synchronized (service) {
            service.calibrationQueued = false;
            service.handler.removeCallbacks(service.calibrationTimeout);
            if (service.navigationPipeline.calibrationPhase() != 4) {
                service.navigationPipeline.resetCalibration();
            }
        }
    }

    private void queueCalibration() {
        calibrationQueued = true;
        calibrationStatus = "Aguardando a captura de um quadro novo. Mantenha o personagem parado.";
        handler.removeCallbacks(calibrationTimeout);
        handler.postDelayed(calibrationTimeout, 4000);
    }

    private void switchCalibrationToScene() {
        sceneTracking = true;
        invalidateFrames();
        queueCalibration();
        calibrationStatus = "Minimapa indisponível para calibrar. Preparando leitura pela cena.";
    }

    private void completeCalibration(Frame frame) {
        if (frame.minimapCandidate == null) {
            calibrationStatus = "Aguardando região visual válida na captura.";
            return;
        }
        calibrationStatus = navigationPipeline.calibrationStep(
                frame.minimapCandidate, frame.timestampNanos, System.nanoTime());
        if (navigationPipeline.awaitingCalibrationMotion()) {
            calibrationStatus = "Aguardando o movimento do personagem aparecer na captura.";
            return;
        }
        calibrationQueued = false;
        handler.removeCallbacks(calibrationTimeout);
    }

    static String rehearse(String action) {
        ScreenCaptureService service = activeService;
        if (service == null) return "Ative a captura visual primeiro.";
        synchronized (service) {
            if (service.projection == null) return "Ative a captura visual primeiro.";
            rehearsalStatus = service.navigationPipeline.rehearse(action, System.nanoTime());
            service.saveSqmRoute();
            return rehearsalStatus;
        }
    }

    /** Reuse the original Traçar SQM visual landmark contract for classic recording. */
    static boolean confirmRecordedStand(int x, int y) {
        ScreenCaptureService service = activeService;
        if (service == null) return false;
        synchronized (service) {
            if (service.projection == null || !service.navigationPipeline.hasFreshPosition()
                    || service.latestMinimap == null) return false;
            MinimapSnapshot snapshot = service.latestMinimap;
            if (!snapshot.update.accepted || snapshot.update.playerX != x
                    || snapshot.update.playerY != y
                    || System.nanoTime() - snapshot.timestampNanos > 1_500_000_000L) return false;
            return service.navigationPipeline.rememberVerifiedLandmark(x, y);
        }
    }

    private static final int HUNT_VISUAL_PIXEL_BUDGET = 6_500_000;

    static String snapshotHuntReference() {
        ScreenCaptureService service = activeService;
        if (service == null) return null;
        synchronized (service) {
            try {
                java.io.ByteArrayOutputStream bytes = new java.io.ByteArrayOutputStream();
                DataOutputStream out = new DataOutputStream(bytes);
                out.writeBoolean(service.sceneTracking);
                if (!service.navigationPipeline.writeVisualReference(out, HUNT_VISUAL_PIXEL_BUDGET))
                    return null;
                return android.util.Base64.encodeToString(bytes.toByteArray(), android.util.Base64.NO_WRAP);
            } catch (IOException error) {
                Log.w("BielScreenCapture", "Falha ao guardar referência visual da hunt.", error);
                return null;
            }
        }
    }

    static boolean openHuntReference(Route route) {
        ScreenCaptureService service = activeService;
        if (service == null || !route.target.equals(RecorderService.foregroundPackage)) return false;
        synchronized (service) {
            if (service.projection == null || !service.matchesMapAspect(route.width, route.height)) return false;
            try (DataInputStream in = new DataInputStream(new java.io.ByteArrayInputStream(
                    android.util.Base64.decode(route.visualReference, android.util.Base64.NO_WRAP)))) {
                boolean scene = in.readBoolean();
                MinimapNavigationPipeline restored = newNavigationPipeline();
                restored.readVisualReference(in, HUNT_VISUAL_PIXEL_BUDGET);
                service.previousHuntPipeline = service.navigationPipeline;
                service.previousHuntScene = service.sceneTracking;
                service.navigationPipeline = restored;
                service.sceneTracking = scene;
                service.loadedSqmProfile = service.sqmProfile(route.target);
                latestMinimap = null;
                return true;
            } catch (IOException | IllegalArgumentException error) {
                Log.w("BielScreenCapture", "Falha ao abrir referência visual da hunt.", error);
                return false;
            }
        }
    }

    static void closeHuntReference() {
        ScreenCaptureService service = activeService;
        if (service == null) return;
        synchronized (service) {
            if (service.previousHuntPipeline == null) return;
            service.navigationPipeline = service.previousHuntPipeline;
            service.previousHuntPipeline = null;
            service.sceneTracking = service.previousHuntScene;
            service.navigationPipeline.interruptCapture();
            latestMinimap = null;
        }
    }

    static boolean minimapCalibrated() {
        ScreenCaptureService service = activeService;
        if (service == null) return false;
        synchronized (service) {
            return !service.sceneTracking && service.navigationPipeline.calibrationPhase() == 4;
        }
    }

    private boolean matchesMapAspect(int width, int height) {
        if (width <= 0 || height <= 0 || captureWidth <= 0 || captureHeight <= 0) return false;
        return Math.abs((long) captureWidth * height - (long) captureHeight * width)
                <= Math.max(width, height);
    }

    static int[] mapCellAt(float x, float y, int width, int height) {
        ScreenCaptureService service = activeService;
        if (service == null) return null;
        synchronized (service) {
            if (service.sceneTracking || !service.matchesMapAspect(width, height)) return null;
            return service.navigationPipeline.mapCellAt(x * service.captureWidth / width,
                    y * service.captureHeight / height, System.nanoTime());
        }
    }

    static float[] mapScreenPoint(int x, int y, int width, int height) {
        ScreenCaptureService service = activeService;
        if (service == null) return null;
        synchronized (service) {
            if (service.sceneTracking || !service.matchesMapAspect(width, height)) return null;
            float[] point = service.navigationPipeline.mapScreenPoint(x, y, System.nanoTime());
            if (point == null) return null;
            return new float[]{point[0] * width / service.captureWidth,
                    point[1] * height / service.captureHeight};
        }
    }

    static boolean startDriving() {
        ScreenCaptureService service = activeService;
        if (service == null) {
            rehearsalStatus = "Ative a captura visual para rodar a rota.";
            return false;
        }
        synchronized (service) {
            boolean started = service.navigationPipeline.startDriving(System.nanoTime(), true);
            rehearsalStatus = service.navigationPipeline.rehearsalStatus();
            if (started) service.saveSqmRoute();
            return started;
        }
    }

    static boolean drive(java.util.function.IntPredicate send) {
        ScreenCaptureService service = activeService;
        if (service == null) return false;
        synchronized (service) {
            boolean active = service.navigationPipeline.drive(System.nanoTime(),
                    android.os.SystemClock.elapsedRealtime(), send);
            rehearsalStatus = service.navigationPipeline.rehearsalStatus();
            return active;
        }
    }

    static void stopDriving() {
        ScreenCaptureService service = activeService;
        if (service != null) service.navigationPipeline.stopDriving();
    }

    private static MinimapNavigationPipeline newNavigationPipeline() {
        return new MinimapNavigationPipeline(new MinimapScaleCalibration(), 256, 256);
    }

    static String[] namedSqmRoutes() {
        ScreenCaptureService service = activeService;
        if (service == null) return new String[0];
        synchronized (service) {
            File directory = service.namedSqmDirectory();
            String[] names = directory == null ? null : directory.list((dir, name) -> name.endsWith(".sqm"));
            if (names == null) return new String[0];
            java.util.Arrays.sort(names, String.CASE_INSENSITIVE_ORDER);
            for (int i = 0; i < names.length; i++) names[i] = names[i].substring(0, names[i].length() - 4);
            return names;
        }
    }

    static String saveNamedSqmRoute(String name) {
        ScreenCaptureService service = activeService;
        if (service == null) return "Ative a captura para salvar a rota SQM.";
        name = name.trim();
        if (name.isEmpty() || name.length() > 60 || name.contains("/") || name.contains("\\")
                || name.chars().anyMatch(Character::isISOControl)) return "Digite um nome válido para a rota.";
        synchronized (service) {
            File directory = service.namedSqmDirectory();
            if (directory == null) return "Selecione o jogo para salvar a rota SQM.";
            if (!directory.isDirectory() && !directory.mkdirs()) return "Não foi possível criar a pasta de rotas.";
            File destination = new File(directory, name + ".sqm");
            if (destination.exists()) return "Já existe uma rota SQM com esse nome.";
            try {
                return service.writeSqmRoute(new AtomicFile(destination))
                        ? "Rota SQM salva: " + name : "Trace pelo menos dois SQMs antes de salvar.";
            } catch (IOException error) {
                Log.w("BielScreenCapture", "Falha ao salvar rota SQM nomeada.", error);
                return "Não foi possível salvar a rota SQM.";
            }
        }
    }

    static String openNamedSqmRoute(String name) {
        ScreenCaptureService service = activeService;
        if (service == null) return "Ative a captura para abrir a rota SQM.";
        synchronized (service) {
            File directory = service.namedSqmDirectory();
            if (directory == null || !java.util.Arrays.asList(namedSqmRoutes()).contains(name))
                return "Rota SQM indisponível nesta orientação.";
            try {
                service.loadSqmRoute(new AtomicFile(new File(directory, name + ".sqm")));
                service.loadedSqmProfile = directory.getName();
                service.saveSqmRoute();
                return "Rota SQM aberta: " + name + ". Aguardando reconhecer a posição.";
            } catch (IOException error) {
                Log.w("BielScreenCapture", "Falha ao abrir rota SQM nomeada.", error);
                return "Não foi possível abrir a rota SQM.";
            }
        }
    }

    private File namedSqmDirectory() {
        String target = getSharedPreferences("settings", MODE_PRIVATE).getString("capture_game", "");
        return target.isEmpty() || projection == null ? null
                : new File(new File(getFilesDir(), "named-sqm"), sqmProfile(target));
    }

    private String sqmProfile(String target) {
        return "sqm-v1-" + target.replaceAll("[^A-Za-z0-9_.]", "_")
                + "-" + captureWidth + "x" + captureHeight + "-" + captureRotation;
    }

    private void restoreSqmRoute(String target) {
        if (target.isEmpty()) return;
        String profile = sqmProfile(target);
        if (profile.equals(loadedSqmProfile)) return;
        loadedSqmProfile = profile;
        AtomicFile file = new AtomicFile(new File(getFilesDir(), profile));
        if (!file.getBaseFile().exists()) return;
        try {
            loadSqmRoute(file);
        } catch (IOException error) {
            Log.w("BielScreenCapture", "Falha ao recuperar rota SQM salva.", error);
        }
    }

    private void loadSqmRoute(AtomicFile file) throws IOException {
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(file.openRead()))) {
            boolean savedScene = in.readBoolean();
            MinimapNavigationPipeline restored = newNavigationPipeline();
            restored.readSavedRoute(in);
            navigationPipeline = restored;
            sceneTracking = savedScene;
            latestMinimap = null;
            rehearsalStatus = restored.rehearsalStatus();
        }
    }

    private void saveSqmRoute() {
        String target = getSharedPreferences("settings", MODE_PRIVATE).getString("capture_game", "");
        if (target.isEmpty() || !target.equals(RecorderService.foregroundPackage)) return;
        try {
            writeSqmRoute(new AtomicFile(new File(getFilesDir(), sqmProfile(target))));
        } catch (IOException error) {
            Log.w("BielScreenCapture", "Falha ao salvar rota SQM.", error);
            rehearsalStatus = "Não foi possível salvar a rota SQM no aparelho.";
        }
    }

    private boolean writeSqmRoute(AtomicFile file) throws IOException {
        FileOutputStream stream = file.startWrite();
        boolean saved = false;
        try {
            DataOutputStream out = new DataOutputStream(new BufferedOutputStream(stream));
            out.writeBoolean(sceneTracking);
            if (!navigationPipeline.writeSavedRoute(out)) return false;
            out.flush();
            file.finishWrite(stream);
            saved = true;
            return true;
        } finally {
            if (!saved) file.failWrite(stream);
        }
    }

    private void updateMinimap(Frame frame) {
        MinimapNavigationPipeline.Update update = navigationPipeline.acceptFrame(
                frame.minimapCandidate, frame.timestampNanos);
        MinimapSnapshot snapshot = new MinimapSnapshot(update, frame.timestampNanos);
        latestMinimap = snapshot;
        synchronized (recordingFrames) {
            if (RecorderService.recordingSqmFrames) {
                if (recordingFrames.size() == RECORDING_FRAME_BUFFER_SIZE) {
                    recordingFrames.clear();
                    recordingFrames.addLast(new MinimapSnapshot(null, frame.timestampNanos));
                }
                recordingFrames.addLast(snapshot);
            }
        }
        rehearsalStatus = navigationPipeline.updateRehearsal(frame.timestampNanos,
                android.os.SystemClock.elapsedRealtime());
    }

    private void invalidateFrames() {
        previousHuntPipeline = null;
        clearRecordingFrames();
        calibrationQueued = false;
        if (handler != null) handler.removeCallbacks(calibrationTimeout);
        calibrationStatus = "";
        navigationPipeline.resetCalibration();
        latestFrame = null;
        latestMinimap = null;
        huntFrame = null;
        battleFrame = null;
        sceneFeatureFrame = lootHeaderFrame = lootSlotFrame = null;
        rehearsalStatus = "";
        latestFrameAtMillis = 0L;
        lastMinimapAt = 0L;
    }

    private void releaseProjectionSession() {
        if (handler != null) handler.removeCallbacks(firstFrameTimeout);
        invalidateFrames();
        if (displayManager != null && displayListener != null) {
            try { displayManager.unregisterDisplayListener(displayListener); }
            catch (RuntimeException ignored) { }
        }
        displayListener = null;
        displayManager = null;
        // Stop the virtual display producer before closing its ImageReader surface.
        if (display != null) {
            display.release();
            display = null;
        }
        if (reader != null) {
            reader.setOnImageAvailableListener(null, null);
            reader.close();
            reader = null;
        }
        if (projection != null) {
            if (projectionCallback != null) {
                try { projection.unregisterCallback(projectionCallback); }
                catch (RuntimeException ignored) { }
                projectionCallback = null;
            }
            projection.stop();
            projection = null;
        }
        captureWidth = captureHeight = captureDensity = 0;
    }

    @Override public synchronized void onDestroy() {
        if (activeService == this) activeService = null;
        captureStatus = "Captura desligada";
        releaseProjectionSession();
        if (worker != null) { worker.quitSafely(); worker = null; }
        super.onDestroy();
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    public static final class MinimapSnapshot {
        public final MinimapNavigationPipeline.Update update;
        public final long timestampNanos;

        MinimapSnapshot(MinimapNavigationPipeline.Update update, long timestampNanos) {
            this.update = update;
            this.timestampNanos = timestampNanos;
        }
    }

    public static final class Frame {
        public final int width, height;
        public final long timestampNanos;
        public final MinimapRegion.Crop minimapCandidate;
        public final boolean scene;
        Frame(int width, int height, long timestampNanos, MinimapRegion.Crop minimapCandidate, boolean scene) {
            this.width = width; this.height = height;
            this.timestampNanos = timestampNanos; this.minimapCandidate = minimapCandidate;
            this.scene = scene;
        }
    }
}
