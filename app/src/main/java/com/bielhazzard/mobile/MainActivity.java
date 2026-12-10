package com.bielhazzard.mobile;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;
import android.provider.Settings;
import android.graphics.Color;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.Switch;
import android.widget.TextView;

public final class MainActivity extends Activity {
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout page = new LinearLayout(this);
        page.setOrientation(LinearLayout.VERTICAL);
        page.setGravity(Gravity.CENTER_VERTICAL);
        page.setPadding(dp(24), dp(24), dp(24), dp(24));
        page.setBackgroundColor(Color.rgb(7, 17, 29));
        setContentView(page);
        TextView title = label("Biel Hazzard Mobile", 28);
        title.setTextColor(0xff63d8ff);
        page.addView(title);
        page.addView(label("Ative a Acessibilidade e mostre os controles. Abra o jogo e toque em Gravar. Toque em Stand para marcar um ponto da sequ�ncia.", 16));
        Switch loop = new Switch(this);
        loop.setText("Repetir rota");
        loop.setTextColor(0xffd9e9f5);
        loop.setChecked(getSharedPreferences("settings", MODE_PRIVATE).getBoolean("loop", true));
        loop.setOnCheckedChangeListener((v, checked) -> getSharedPreferences("settings", MODE_PRIVATE)
                .edit().putBoolean("loop", checked).apply());
        page.addView(loop);
        addButton(page, "Abrir Acessibilidade", v -> startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)));
        addButton(page, "Mostrar controles", v -> {
            RecorderService recorder = RecorderService.connected;
            if (recorder == null) {
                android.widget.Toast.makeText(this, "Ative Biel Hazzard Mobile na Acessibilidade.", android.widget.Toast.LENGTH_LONG).show();
                return;
            }
            recorder.showControls();
            moveTaskToBack(true);
        });
        page.addView(label("A grava��o aceita um dedo. O Stand pausa a reprodu��o para voc� confirmar a posi��o.", 14));
    }
    private TextView label(String text, int size) {
        TextView result = new TextView(this);
        result.setText(text);
        result.setTextColor(0xffd9e9f5);
        result.setTextSize(size);
        result.setPadding(0, 0, 0, dp(14));
        return result;
    }
    private void addButton(LinearLayout column, String text, View.OnClickListener listener) {
        Button button = new Button(this);
        button.setAllCaps(false);
        button.setText(text);
        button.setOnClickListener(listener);
        column.addView(button);
    }
    private int dp(int value) { return Math.round(value * getResources().getDisplayMetrics().density); }
}
