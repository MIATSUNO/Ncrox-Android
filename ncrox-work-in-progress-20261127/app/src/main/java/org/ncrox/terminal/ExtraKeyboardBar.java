package org.ncrox.terminal;

import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/** Scrollable, user-configurable terminal key row. Preferences remain private to this app. */
final class ExtraKeyboardBar extends HorizontalScrollView {
    interface Listener { void onKeyPressed(String keyId); }

    private static final String PREFS = "ncrox_extra_keyboard";
    private static final String VISIBLE_KEYS = "visible_keys";
    private static final String[] IDS = {"ESC", "TAB", "CTRL", "UP", "DOWN", "LEFT", "RIGHT", "HOME", "END", "PGUP", "PGDN", "COPY", "PASTE"};
    private static final String[] LABELS = {"Esc", "Tab", "Ctrl", "↑", "↓", "←", "→", "Home", "End", "PgUp", "PgDn", "Copiar", "Colar"};
    private static final Set<String> DEFAULTS = new HashSet<>(Arrays.asList("ESC", "TAB", "CTRL", "UP", "DOWN", "LEFT", "RIGHT", "COPY", "PASTE"));

    private final Listener listener;
    private final SharedPreferences preferences;
    private final LinearLayout row;

    ExtraKeyboardBar(Context context, Listener listener) {
        super(context);
        this.listener = listener;
        preferences = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        setHorizontalScrollBarEnabled(false);
        setFillViewport(false);
        setBackgroundColor(Color.rgb(18, 25, 32));
        row = new LinearLayout(context);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);
        row.setPadding(dp(6), dp(4), dp(6), dp(4));
        addView(row, new LayoutParams(LayoutParams.WRAP_CONTENT, LayoutParams.MATCH_PARENT));
        rebuild();
    }

    private void rebuild() {
        row.removeAllViews();
        Set<String> visible = getVisibleKeys();
        for (int i = 0; i < IDS.length; i++) {
            final String id = IDS[i];
            if (!visible.contains(id)) continue;
            addButton(LABELS[i], () -> listener.onKeyPressed(id));
        }
        addButton("⚙", this::showConfiguration);
    }

    private void addButton(String label, Runnable action) {
        Button button = new Button(getContext());
        button.setText(label);
        button.setTextColor(Color.rgb(230, 238, 245));
        button.setTextSize(13);
        button.setAllCaps(false);
        button.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        button.setMinWidth(dp(44));
        button.setMinimumWidth(dp(44));
        button.setMinHeight(dp(38));
        button.setMinimumHeight(dp(38));
        button.setPadding(dp(8), 0, dp(8), 0);
        button.setFocusable(false);
        GradientDrawable background = new GradientDrawable();
        background.setColor(Color.rgb(37, 50, 62));
        background.setCornerRadius(dp(6));
        button.setBackground(background);
        button.setOnClickListener(v -> action.run());
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(LayoutParams.WRAP_CONTENT, dp(40));
        lp.setMargins(dp(3), 0, dp(3), 0);
        row.addView(button, lp);
    }

    private Set<String> getVisibleKeys() {
        Set<String> saved = preferences.getStringSet(VISIBLE_KEYS, null);
        Set<String> result = new HashSet<>(saved == null ? DEFAULTS : saved);
        // Ignore unknown stored IDs and preserve a safe, usable default if the set is empty.
        result.retainAll(new HashSet<>(Arrays.asList(IDS)));
        if (result.isEmpty()) result.addAll(DEFAULTS);
        return result;
    }

    private void showConfiguration() {
        final boolean[] checked = new boolean[IDS.length];
        Set<String> visible = getVisibleKeys();
        List<String> labels = new ArrayList<>();
        for (int i = 0; i < IDS.length; i++) {
            labels.add(LABELS[i]);
            checked[i] = visible.contains(IDS[i]);
        }
        new AlertDialog.Builder(getContext())
            .setTitle("Teclas extras")
            .setMultiChoiceItems(labels.toArray(new String[0]), checked, (dialog, which, isChecked) -> checked[which] = isChecked)
            .setNegativeButton("Cancelar", null)
            .setPositiveButton("Salvar", (dialog, which) -> {
                Set<String> selected = new HashSet<>();
                for (int i = 0; i < IDS.length; i++) if (checked[i]) selected.add(IDS[i]);
                if (selected.isEmpty()) selected.addAll(DEFAULTS);
                preferences.edit().putStringSet(VISIBLE_KEYS, selected).apply();
                rebuild();
            })
            .show();
    }

    private int dp(int value) { return (int) (value * getResources().getDisplayMetrics().density + 0.5f); }
}
