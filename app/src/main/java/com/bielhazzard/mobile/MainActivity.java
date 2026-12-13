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
import android.text.InputFilter;
import android.view.View;
import android.widget.AdapterView;
import android.widget.ArrayAdapter;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.Spinner;
import android.widget.Switch;
import android.widget.TextView;
import android.widget.Toast;
import java.io.InputStream;
import java.io.OutputStream;
import java.util.ArrayList;
import java.util.List;

public final class MainActivity extends Activity {
    private static final int IMPORT_HUNT = 10, EXPORT_HUNT = 11, CAPTURE_SCREEN = 12;
    private Hunts hunts;
    private Spinner savedHunts;
    private Button exportButton, renameButton, deleteButton;
    private EditText name;
    private String pendingExport;
    private List<Hunts.Entry> entries = new ArrayList<>();

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        hunts = new Hunts(this);
        if (state != null) pendingExport = state.getString("pendingExport");
        ScrollView scroll = new ScrollView(this);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setPadding(dp(24), dp(24), dp(24), dp(24));
        scroll.setBackgroundColor(Color.rgb(7, 17, 29));
        scroll.addView(page);
        setContentView(scroll);

        TextView title = label("Biel Hazzard Mobile 0.3.0", 28);
        title.setTextColor(0xff63d8ff);
        page.addView(title);
        TextView limitation = label("Selecione uma hunt e toque em Start no controle flutuante, com o jogo aberto no ponto inicial. Start repete os gestos gravados. Use Simular para testar o traçado em SQMs.", 14);
        limitation.setTextColor(0xffffc66d);
        page.addView(limitation);
        page.addView(label("Minhas hunts", 19));
        savedHunts = new Spinner(this);
        page.addView(savedHunts);
        addButton(page, "Importar hunt", v -> openImport());
        exportButton = addButton(page, "Exportar hunt selecionada", v -> openExport());
        renameButton = addButton(page, "Renomear hunt", v -> renameHunt());
        deleteButton = addButton(page, "Excluir hunt", v -> deleteHunt());

        name = new EditText(this);
        name.setSingleLine(true);
        name.setTextColor(0xffd9e9f5);
        name.setHintTextColor(0xffa6bdd0);
        name.setHint("Nome da próxima hunt (opcional)");
        name.setFilters(new InputFilter[]{ new InputFilter.LengthFilter(80) });
        page.addView(name);

        Switch loop = new Switch(this);
        loop.setText("Repetir rota");
        loop.setTextColor(0xffd9e9f5);
        loop.setChecked(getSharedPreferences("settings", MODE_PRIVATE).getBoolean("loop", false));
        loop.setOnCheckedChangeListener((v, checked) -> getSharedPreferences("settings", MODE_PRIVATE)
                .edit().putBoolean("loop", checked).apply());
        page.addView(loop);
        Button game = addButton(page, "Escolher jogo para captura", v -> chooseCaptureGame((Button) v));
        showCaptureGame(game);
        Switch automatic = new Switch(this);
        automatic.setText("Calibrar automaticamente ao abrir o jogo");
        automatic.setTextColor(0xffd9e9f5);
        automatic.setChecked(getSharedPreferences("settings", MODE_PRIVATE)
                .getBoolean("automatic_calibration", true));
        automatic.setOnCheckedChangeListener((v, checked) -> getSharedPreferences("settings", MODE_PRIVATE)
                .edit().putBoolean("automatic_calibration", checked).apply());
        page.addView(automatic);
        addButton(page, "Ativar captura visual", v -> requestScreenCapture());
        addButton(page, "Parar captura visual", v -> {
            stopService(new Intent(this, ScreenCaptureService.class));
            notice("Captura visual encerrada.");
        });
        addButton(page, "Abrir Acessibilidade", v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        addButton(page, "Mostrar controles", v -> {
            RecorderService recorder = RecorderService.connected;
            if (recorder == null) {
                notice("Ative este Biel Hazzard Mobile na Acessibilidade.");
                return;
            }
            recorder.setNextName(name.getText().toString());
            recorder.showControls();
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

    @Override protected void onResume() {
        super.onResume();
        refreshHunts();
    }

    @Override protected void onSaveInstanceState(Bundle out) {
        super.onSaveInstanceState(out);
        out.putString("pendingExport", pendingExport);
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

    private void refreshHunts() {
        entries = hunts.entries();
        ArrayList<String> labels = new ArrayList<>();
        int selected = 0;
        String id = hunts.selectedId();
        for (int i = 0; i < entries.size(); i++) {
            Hunts.Entry entry = entries.get(i);
            labels.add(entry.name);
            if (entry.id.equals(id)) selected = i;
        }
        if (labels.isEmpty()) labels.add("Nenhuma hunt salva");
        savedHunts.setOnItemSelectedListener(null);
        ArrayAdapter<String> adapter = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, labels);
        adapter.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        savedHunts.setAdapter(adapter);
        savedHunts.setSelection(selected, false);
        exportButton.setEnabled(!entries.isEmpty());
        renameButton.setEnabled(!entries.isEmpty());
        deleteButton.setEnabled(!entries.isEmpty());
        savedHunts.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> parent, View view, int position, long ignored) {
                if (position < entries.size()) hunts.select(entries.get(position).id);
            }
            @Override public void onNothingSelected(AdapterView<?> parent) { }
        });
    }

    private Hunts.Entry selectedEntry() {
        int index = savedHunts.getSelectedItemPosition();
        return index >= 0 && index < entries.size() ? entries.get(index) : null;
    }

    private void renameHunt() {
        Hunts.Entry entry = selectedEntry();
        if (entry == null) return;
        EditText input = new EditText(this);
        input.setSingleLine(true);
        input.setFilters(new InputFilter[]{new InputFilter.LengthFilter(80)});
        input.setText(entry.name);
        new AlertDialog.Builder(this).setTitle("Renomear hunt").setView(input)
                .setNegativeButton("Cancelar", null)
                .setPositiveButton("Salvar", (dialog, button) -> {
                    try {
                        hunts.rename(entry.id, input.getText().toString());
                        refreshHunts();
                    } catch (Exception error) {
                        notice("Não foi possível renomear a hunt.");
                    }
                }).show();
    }

    private void deleteHunt() {
        Hunts.Entry entry = selectedEntry();
        if (entry == null) return;
        new AlertDialog.Builder(this).setTitle("Excluir hunt")
                .setMessage("Excluir “" + entry.name + "”?")
                .setNegativeButton("Cancelar", null)
                .setPositiveButton("Excluir", (dialog, button) -> {
                    try {
                        hunts.delete(entry.id);
                        refreshHunts();
                    } catch (Exception error) {
                        notice("Não foi possível excluir a hunt.");
                    }
                }).show();
    }

    private void openImport() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.setType("*/*");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(intent, IMPORT_HUNT);
    }

    private void openExport() {
        Hunts.Entry entry = selectedEntry();
        if (entry == null) return;
        pendingExport = entry.id;
        Intent intent = new Intent(Intent.ACTION_CREATE_DOCUMENT);
        intent.setType("application/json");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.putExtra(Intent.EXTRA_TITLE, entry.name.replace('/', '-').replace(':', '-') + ".json");
        startActivityForResult(intent, EXPORT_HUNT);
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == CAPTURE_SCREEN) {
            if (result == RESULT_OK && data != null) startScreenCapture(result, data);
            else notice("Permissão de captura cancelada.");
            return;
        }
        if (result != RESULT_OK || data == null || data.getData() == null) return;
        try {
            if (request == IMPORT_HUNT) {
                try (InputStream stream = getContentResolver().openInputStream(data.getData())) {
                    if (stream == null) throw new IllegalStateException("Arquivo indisponível.");
                    notice("Importada: " + hunts.importFrom(stream));
                }
                refreshHunts();
            } else if (request == EXPORT_HUNT && pendingExport != null) {
                byte[] bytes = hunts.exportEntry(pendingExport);
                try (OutputStream stream = getContentResolver().openOutputStream(data.getData(), "wt")) {
                    if (stream == null) throw new IllegalStateException("Destino indisponível.");
                    stream.write(bytes);
                }
                notice("Hunt exportada.");
            }
        } catch (Exception error) {
            notice("Falha com o arquivo. Confira se é uma hunt do Biel Hazzard Mobile.");
        }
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
