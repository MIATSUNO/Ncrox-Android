package com.ncrox.satanachia;

import android.app.Activity;
import android.graphics.Color;
import android.graphics.Typeface;
import android.os.Bundle;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

/** Deliberately fail-closed Store landing screen: no trusted catalog is configured. */
public final class StoreActivity extends Activity {
    private static final int BG = Color.rgb(0, 0, 0);
    private static final int ACCENT = Color.rgb(125, 255, 99);
    private static final int TEXT = Color.rgb(220, 220, 220);

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        getWindow().setStatusBarColor(BG);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);
        root.setPadding(24, 28, 24, 20);

        TextView title = new TextView(this);
        title.setText("SATANACHIA STORE");
        title.setTextColor(ACCENT);
        title.setTextSize(20);
        title.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        root.addView(title);

        ScrollView scroll = new ScrollView(this);
        TextView status = new TextView(this);
        status.setTextColor(TEXT);
        status.setTextSize(15);
        status.setPadding(0, 24, 0, 24);
        status.setText("Catálogo: indisponível\n\nNão há catálogo confiável configurado nesta versão.\n\nDownloads e instalação estão bloqueados. Nenhum pacote foi baixado ou validado.\n\nPacotes executáveis não são instalados nem executados por esta tela.");
        scroll.addView(status);
        root.addView(scroll, new LinearLayout.LayoutParams(-1, 0, 1f));

        Button back = new Button(this);
        back.setText("Voltar ao terminal");
        back.setAllCaps(false);
        back.setOnClickListener(new View.OnClickListener() {
            @Override public void onClick(View v) { finish(); }
        });
        root.addView(back, new LinearLayout.LayoutParams(-1, -2));
        setContentView(root);
    }
}
