package com.bielhazzard.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.media.projection.MediaProjectionConfig;
import android.content.Context;
import android.media.projection.MediaProjectionManager;
import android.os.Build;
import android.content.Intent;
import android.graphics.Color;
import android.os.Bundle;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;
import java.util.ArrayList;
import java.util.List;

public final class MainActivity extends Activity {
    private static final int CAPTURE_SCREEN = 12;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(24), dp(24), dp(24), dp(24));
        scroll.setBackgroundColor(Color.rgb(7, 17, 29));
        scroll.addView(page);
        setContentView(scroll);

        TextView title = label("Biel Hazzard Hunt • Android", 28);
        title.setTextColor(0xff63d8ff);
        page.addView(title);
        TextView limitation = label("Escolha o jogo, habilite a Acessibilidade, autorize a captura e abra os controles Hunt. Com o jogo visível, selecione o minimapa e marque seus destinos.", 14);
        limitation.setTextColor(0xffffc66d);
        page.addView(limitation);
        Button game = addButton(page, "Escolher jogo para captura", v -> chooseCaptureGame((Button) v));
        showCaptureGame(game);
        addButton(page, "Ativar captura visual", v -> requestScreenCapture());
        addButton(page, "Parar captura visual", v -> {
            stopService(new Intent(this, ScreenCaptureService.class));
            notice("Captura visual encerrada.");
        });
        addButton(page, "Abrir Acessibilidade", v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        addButton(page, "Mostrar controles Hunt", v -> {
            RecorderService recorder = RecorderService.connected;
            if (recorder == null) {
                notice("Ative este Biel Hazzard Mobile na Acessibilidade.");
                return;
            }
            recorder.showHuntControls();
            String target = getSharedPreferences("settings", MODE_PRIVATE).getString("capture_game", "");
            Intent launch = target.isEmpty() ? null : getPackageManager().getLaunchIntentForPackage(target);
            if (launch == null) moveTaskToBack(true);
            else startActivity(launch);
        });
    }

    private void showCaptureGame(Button button) {
        String name = getSharedPreferences("settings", MODE_PRIVATE).getString("capture_game_label", "");
        button.setText(name.isEmpty() ? "Escolher jogo para captura" : "Jogo da captura • " + name);
    }

    private void chooseCaptureGame(Button button) {
        android.content.pm.PackageManager manager = getPackageManager();
        Intent launcher = new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER);
        java.util.Map<String, String> apps = new java.util.LinkedHashMap<>();
        for (android.content.pm.ResolveInfo info : manager.queryIntentActivities(launcher, 0)) {
            String id = info.activityInfo.packageName;
            if (!id.equals(getPackageName())) apps.putIfAbsent(id, info.loadLabel(manager).toString());
        }
        List<String> ids = new ArrayList<>(apps.keySet());
        ids.sort(java.util.Comparator.comparing(apps::get, String.CASE_INSENSITIVE_ORDER));
        String[] choices = new String[ids.size()];
        for (int i = 0; i < ids.size(); i++) choices[i] = apps.get(ids.get(i)) + "  (" + ids.get(i) + ")";
        new AlertDialog.Builder(this).setTitle("Escolher jogo para captura")
                .setItems(choices, (dialog, which) -> {
                    String id = ids.get(which);
                    getSharedPreferences("settings", MODE_PRIVATE).edit()
                            .putString("capture_game", id).putString("capture_game_label", apps.get(id)).apply();
                    showCaptureGame(button);
                }).setNegativeButton("Cancelar", null).show();
    }

    private void requestScreenCapture() {
        MediaProjectionManager manager = (MediaProjectionManager)getSystemService(Context.MEDIA_PROJECTION_SERVICE);
        Intent consent = Build.VERSION.SDK_INT >= 34
                ? manager.createScreenCaptureIntent(MediaProjectionConfig.createConfigForDefaultDisplay())
                : manager.createScreenCaptureIntent();
        startActivityForResult(consent, CAPTURE_SCREEN);
    }

    private void startScreenCapture(int resultCode, Intent permissionData) {
        Intent service = new Intent(this, ScreenCaptureService.class);
        service.putExtra("resultCode", resultCode);
        service.putExtra("projectionData", permissionData);
        if (Build.VERSION.SDK_INT >= 26) startForegroundService(service);
        else startService(service);
        notice("Captura autorizada. A análise permanece no aparelho.");
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request != CAPTURE_SCREEN) return;
        if (result == RESULT_OK && data != null) startScreenCapture(result, data);
        else notice("Permissão de captura cancelada.");
    }

    private void notice(String message) { Toast.makeText(this, message, Toast.LENGTH_LONG).show(); }
    private TextView label(String text, int size) {
        TextView result = new TextView(this);
        result.setText(text);
        result.setTextColor(0xffd9e9f5);
        result.setTextSize(size);
        result.setPadding(0, 0, 0, dp(14));
        return result;
    }
    private Button addButton(LinearLayout column, String text, View.OnClickListener listener) {
        Button button = new Button(this);
        button.setAllCaps(false);
        button.setText(text);
        button.setOnClickListener(listener);
        column.addView(button);
        return button;
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}
