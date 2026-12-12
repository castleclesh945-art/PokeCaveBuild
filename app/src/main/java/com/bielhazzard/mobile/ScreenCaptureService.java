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
import com.bielhazzard.mobile.nav.BlockMotionEstimator;
import com.bielhazzard.mobile.nav.MinimapRegion;
import com.bielhazzard.mobile.nav.MinimapNavigationPipeline;
import com.bielhazzard.mobile.nav.MinimapScaleCalibration;

/**
 * User-consented, on-device screen capture. Frames are downsampled to grayscale
 * and kept only in process memory; no screenshots are written to disk or sent
 * over the network.
 */
public final class ScreenCaptureService extends Service {
    private static final String CHANNEL = "biel_screen_capture";
    private static final int NOTIFICATION_ID = 7402;
    private static volatile ScreenCaptureService activeService;
    public static volatile Frame latestFrame;
    public static volatile MotionSnapshot latestMotion;
    public static volatile MinimapSnapshot latestMinimap;
    static volatile String rehearsalStatus = "";
    public static volatile String captureStatus = "Captura desligada";
    public static volatile long latestFrameAtMillis;
    private final MinimapNavigationPipeline navigationPipeline =
            new MinimapNavigationPipeline(new MinimapScaleCalibration(), 256, 256);
    private Frame previousMotionFrame;
    private long lastMotionAt;
    private HandlerThread worker;
    private Handler handler;
    private MediaProjection projection;
    private MediaProjection.Callback projectionCallback;
    private VirtualDisplay display;
    private ImageReader reader;
    private int captureWidth, captureHeight, captureDensity, captureRotation;
    private DisplayManager displayManager;
    private DisplayManager.DisplayListener displayListener;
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
            Frame frame = convert(image);
            if (frame == null) {
                invalidateFrames();
                captureStatus = "Quadro inválido. Aguardando nova leitura.";
            } else {
                latestFrame = frame;
                latestFrameAtMillis = android.os.SystemClock.elapsedRealtime();
                handler.removeCallbacks(firstFrameTimeout);
                captureStatus = "Captura ativa";
                if (previousMotionFrame == null
                        || previousMotionFrame.width != frame.width
                        || previousMotionFrame.height != frame.height
                        || frame.timestampNanos - lastMotionAt > 2_000_000_000L) {
                    latestMotion = null;
                    navigationPipeline.interruptCapture();
                    updateMinimap(frame);
                    previousMotionFrame = frame;
                    lastMotionAt = frame.timestampNanos;
                } else if (frame.timestampNanos - lastMotionAt >= 500_000_000L) {
                    BlockMotionEstimator.Estimate estimate = BlockMotionEstimator.estimate(
                            previousMotionFrame.grayscale, frame.grayscale,
                            frame.width, frame.height, 16, 4);
                    latestMotion = new MotionSnapshot(estimate, frame.timestampNanos);
                    updateMinimap(frame);
                    previousMotionFrame = frame;
                    lastMotionAt = frame.timestampNanos;
                } else if (frame.minimapCandidate == null) {
                    updateMinimap(frame);
                }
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

    private Frame convert(Image image) {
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
        int outWidth = (width + 1) / 2, outHeight = (height + 1) / 2;
        byte[] gray = new byte[outWidth * outHeight];
        for (int y = 0; y < outHeight; y++) {
            int sourceY = Math.min(height - 1, y * 2);
            for (int x = 0; x < outWidth; x++) {
                int sourceX = Math.min(width - 1, x * 2);
                int offset = base + (sourceY + top) * rowStride + (sourceX + left) * pixelStride;
                if (offset < base || offset + 2 >= buffer.limit()) return null;
                int r = buffer.get(offset) & 255;
                int g = buffer.get(offset + 1) & 255;
                int b = buffer.get(offset + 2) & 255;
                gray[y * outWidth + x] = (byte)((77 * r + 150 * g + 29 * b) >> 8);
            }
        }
        MinimapRegion.Crop minimap = MinimapRegion.isolate(gray, outWidth, outHeight);
        return new Frame(gray, outWidth, outHeight, System.nanoTime(), minimap);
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

    static String calibrateMinimap() {
        ScreenCaptureService service = activeService;
        if (service == null) return "Ative a captura visual primeiro.";
        synchronized (service) {
            Frame frame = latestFrame;
            if (service.projection == null || frame == null) return "Aguardando quadro do minimapa.";
            return service.navigationPipeline.calibrationStep(
                    frame.minimapCandidate, frame.timestampNanos, System.nanoTime());
        }
    }

    static String rehearse(String action) {
        ScreenCaptureService service = activeService;
        if (service == null) return "Ative a captura visual primeiro.";
        synchronized (service) {
            if (service.projection == null) return "Ative a captura visual primeiro.";
            rehearsalStatus = service.navigationPipeline.rehearse(action, System.nanoTime());
            return rehearsalStatus;
        }
    }

    private void updateMinimap(Frame frame) {
        MinimapNavigationPipeline.Update update = navigationPipeline.acceptFrame(
                frame.minimapCandidate, frame.timestampNanos);
        latestMinimap = new MinimapSnapshot(update, frame.timestampNanos);
        rehearsalStatus = navigationPipeline.updateRehearsal(frame.timestampNanos,
                android.os.SystemClock.elapsedRealtime());
    }

    private void invalidateFrames() {
        navigationPipeline.resetCalibration();
        latestFrame = null;
        latestMotion = null;
        latestMinimap = null;
        rehearsalStatus = "";
        latestFrameAtMillis = 0L;
        previousMotionFrame = null;
        lastMotionAt = 0L;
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

    public static final class MotionSnapshot {
        public final boolean valid;
        public final int dx, dy, matchedBlocks;
        public final double confidence, meanError;
        public final long timestampNanos;
        MotionSnapshot(BlockMotionEstimator.Estimate e, long timestamp) {
            valid=e.valid; dx=e.dx; dy=e.dy; matchedBlocks=e.matchedBlocks;
            confidence=e.confidence; meanError=e.meanError; timestampNanos=timestamp;
        }
    }

    public static final class MinimapSnapshot {
        public final MinimapNavigationPipeline.Update update;
        public final long timestampNanos;

        MinimapSnapshot(MinimapNavigationPipeline.Update update, long timestampNanos) {
            this.update = update;
            this.timestampNanos = timestampNanos;
        }
    }

    public static final class Frame {
        public final byte[] grayscale;
        public final int width, height;
        public final long timestampNanos;
        public final MinimapRegion.Crop minimapCandidate;
        Frame(byte[] grayscale, int width, int height, long timestampNanos, MinimapRegion.Crop minimapCandidate) {
            this.grayscale = grayscale; this.width = width; this.height = height;
            this.timestampNanos = timestampNanos; this.minimapCandidate = minimapCandidate;
        }
    }
}
