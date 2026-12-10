package com.bielhazzard.mobile;

import android.app.Activity;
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
    private Button exportButton;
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

        TextView title = label("Biel Hazzard Mobile", 28);
        title.setTextColor(0xff63d8ff);
        page.addView(title);
        TextView limitation = label("AVISO: esta versão grava e reproduz gestos. Ainda não reconhece o minimapa, a posição do personagem, paredes, obstáculos ou Stands. Use somente com supervisão; não é uma CaveBot autônoma.", 14);
        limitation.setTextColor(0xffffc66d);
        page.addView(limitation);
        page.addView(label("Minhas hunts", 19));
        savedHunts = new Spinner(this);
        page.addView(savedHunts);
        addButton(page, "Importar hunt", v -> openImport());
        exportButton = addButton(page, "Exportar hunt selecionada", v -> openExport());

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
            moveTaskToBack(true);
        });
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
        startActivityForResult(manager.createScreenCaptureIntent(), CAPTURE_SCREEN);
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
        savedHunts.setOnItemSelectedListener(new AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(AdapterView<?> parent, View view, int position, long ignored) {
                if (position < entries.size()) hunts.select(entries.get(position).id);
            }
            @Override public void onNothingSelected(AdapterView<?> parent) { }
        });
    }

    private void openImport() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.setType("*/*");
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(intent, IMPORT_HUNT);
    }

    private void openExport() {
        int position = savedHunts.getSelectedItemPosition();
        if (position < 0 || position >= entries.size()) return;
        Hunts.Entry entry = entries.get(position);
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
