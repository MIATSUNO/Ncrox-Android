package org.ncrox.terminal;

import android.app.Activity;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.ScaleGestureDetector;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;
import android.util.TypedValue;

import com.termux.terminal.TerminalSession;
import com.termux.terminal.TerminalSessionClient;
import com.termux.view.TerminalView;
import com.termux.view.TerminalViewClient;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.util.Locale;

/** Minimal private app sandbox. The only accepted shell is the supplied GNU Bash/Bionic binary. */
public final class TerminalActivity extends Activity implements TerminalSessionClient, TerminalViewClient {
    private static final int BG = Color.rgb(12, 17, 22);
    private static final int FG = Color.rgb(223, 231, 238);
    private static final int MUTED = Color.rgb(170, 183, 195);
    private TerminalView terminalView;
    private TextView stateView;
    private TerminalSession session;
    private File homeDir;
    private File bashFile;
    private boolean controlKeyLatched;

    @Override public void onCreate(Bundle savedState) {
        super.onCreate(savedState);
        getWindow().setStatusBarColor(BG);
        getWindow().setNavigationBarColor(BG);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);

        homeDir = new File(getFilesDir(), "home");
        bashFile = new File(getApplicationInfo().nativeLibraryDir, "libbash.so");
        File tempDir = new File(getCacheDir(), "native-tmp");
        if (!homeDir.isDirectory() && !homeDir.mkdirs()) throw new IllegalStateException("Não foi possível criar HOME privado");
        if (!tempDir.isDirectory() && !tempDir.mkdirs()) throw new IllegalStateException("Não foi possível criar TMPDIR privado");

        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(BG);

        TextView heading = new TextView(this);
        heading.setText("NCROX  /  BASH NATIVO");
        heading.setTextColor(FG);
        heading.setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
        heading.setTypeface(android.graphics.Typeface.create("sans-serif-medium", android.graphics.Typeface.NORMAL));
        heading.setGravity(Gravity.CENTER_VERTICAL);
        heading.setPadding(dp(16), 0, dp(12), 0);
        root.addView(heading, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48)));

        terminalView = new TerminalView(this, null);
        terminalView.setBackgroundColor(BG);
        terminalView.setTextSize(dp(14));
        terminalView.setTerminalViewClient(this);
        terminalView.setFocusable(true);
        terminalView.setFocusableInTouchMode(true);
        root.addView(terminalView, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f));

        ExtraKeyboardBar extraKeyboard = new ExtraKeyboardBar(this, this::onExtraKeyPressed);
        root.addView(extraKeyboard, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(48)));

        stateView = new TextView(this);
        stateView.setTextColor(MUTED);
        stateView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 12);
        stateView.setGravity(Gravity.CENTER_VERTICAL);
        stateView.setPadding(dp(12), 0, dp(12), 0);
        root.addView(stateView, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, dp(40)));
        setContentView(root);
        stateView.setText("Preparando sessão local…");
        terminalView.post(this::startBashOrExplain);
    }

    private void startBashOrExplain() {
        if (!bashFile.isFile() || !bashFile.canExecute()) {
            stateView.setText("Bash GNU/Bionic não incluído. Sessão bloqueada; sem fallback.");
            return;
        }
        if (session != null) return;
        String shell = bashFile.getAbsolutePath();
        String home = homeDir.getAbsolutePath();
        String privateBin = new File(getFilesDir(), "native/bin").getAbsolutePath();
        String tmp = new File(getCacheDir(), "native-tmp").getAbsolutePath();
        String[] env = {
            "HOME=" + home,
            "PWD=" + home,
            "SHELL=" + shell,
            "TMPDIR=" + tmp,
            "PATH=" + privateBin + ":/system/bin:/system/xbin",
            "TERM=xterm-256color",
            "COLORTERM=truecolor",
            "LANG=C.UTF-8",
            "LC_ALL=C.UTF-8"
        };
        try {
            session = new TerminalSession(shell, home,
                new String[]{shell, "--noprofile", "--norc", "--interactive"}, env, 10000, this);
            terminalView.attachSession(session);
            terminalView.requestFocus();
            stateView.setText("Bash Bionic • HOME privado • PTY local");
        } catch (Throwable error) {
            session = null;
            stateView.setText("Falha ao iniciar PTY/Bash: " + safeMessage(error));
        }
    }

    private static String safeMessage(Throwable t) {
        String m = t.getMessage();
        if (m == null || m.trim().isEmpty()) m = t.getClass().getSimpleName();
        return m.replace('\n', ' ').replace('\r', ' ');
    }
    private void onExtraKeyPressed(String key) {
        switch (key) {
            case "ESC": sendTerminalText("\u001b"); break;
            case "TAB": sendTerminalText("\t"); break;
            case "CTRL":
                controlKeyLatched = !controlKeyLatched;
                Toast.makeText(this, controlKeyLatched ? "Ctrl ativado para a próxima tecla" : "Ctrl desativado", Toast.LENGTH_SHORT).show();
                break;
            case "UP": sendTerminalText("\u001b[A"); break;
            case "DOWN": sendTerminalText("\u001b[B"); break;
            case "RIGHT": sendTerminalText("\u001b[C"); break;
            case "LEFT": sendTerminalText("\u001b[D"); break;
            case "HOME": sendTerminalText("\u001b[H"); break;
            case "END": sendTerminalText("\u001b[F"); break;
            case "PGUP": sendTerminalText("\u001b[5~"); break;
            case "PGDN": sendTerminalText("\u001b[6~"); break;
            case "COPY": copySelectionToClipboard(); break;
            case "PASTE": pasteFromClipboard(); break;
            default: break;
        }
    }

    private void sendTerminalText(String text) {
        if (session == null || !session.isRunning()) return;
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        session.write(bytes, 0, bytes.length);
        terminalView.requestFocus();
    }

    private ClipboardManager clipboard() {
        return (ClipboardManager) getSystemService(CLIPBOARD_SERVICE);
    }

    private void copySelectionToClipboard() {
        String text = terminalView == null ? null : terminalView.getStoredSelectedText();
        if (text == null || text.isEmpty()) {
            Toast.makeText(this, "Selecione o texto e use Copiar no menu de seleção", Toast.LENGTH_SHORT).show();
            return;
        }
        ClipboardManager manager = clipboard();
        if (manager == null) return;
        manager.setPrimaryClip(ClipData.newPlainText("Ncrox terminal", text));
        Toast.makeText(this, "Texto copiado", Toast.LENGTH_SHORT).show();
    }

    private void pasteFromClipboard() {
        ClipboardManager manager = clipboard();
        if (manager == null || !manager.hasPrimaryClip() || manager.getPrimaryClip() == null || manager.getPrimaryClip().getItemCount() == 0) {
            Toast.makeText(this, "Área de transferência vazia", Toast.LENGTH_SHORT).show();
            return;
        }
        CharSequence text = manager.getPrimaryClip().getItemAt(0).coerceToText(this);
        if (text != null && session != null && session.isRunning() && session.getEmulator() != null) {
            session.getEmulator().paste(text.toString());
            terminalView.requestFocus();
        }
    }

    private int dp(int value) { return (int) (value * getResources().getDisplayMetrics().density + 0.5f); }

    @Override protected void onResume() {
        super.onResume();
        if (terminalView != null) terminalView.setTerminalCursorBlinkerState(true, true);
    }
    @Override protected void onPause() {
        if (terminalView != null) terminalView.setTerminalCursorBlinkerState(false, false);
        super.onPause();
    }
    @Override protected void onDestroy() {
        if (session != null) {
            session.finishIfRunning();
            session = null;
        }
        super.onDestroy();
    }

    // TerminalSessionClient: callbacks are invoked on the UI thread by the upstream engine.
    @Override public void onTextChanged(TerminalSession s) { if (terminalView != null) terminalView.onScreenUpdated(); }
    @Override public void onTitleChanged(TerminalSession s) { }
    @Override public void onSessionFinished(TerminalSession s) {
        if (stateView != null) stateView.setText("Bash terminou (código " + s.getExitStatus() + ")");
    }
    @Override public void onCopyTextToClipboard(TerminalSession s, String text) {
        ClipboardManager manager = clipboard();
        if (manager != null) manager.setPrimaryClip(ClipData.newPlainText("Ncrox terminal", text));
    }
    @Override public void onPasteTextFromClipboard(TerminalSession s) { pasteFromClipboard(); }
    @Override public void onBell(TerminalSession s) { }
    @Override public void onColorsChanged(TerminalSession s) { if (terminalView != null) terminalView.onScreenUpdated(); }
    @Override public void onTerminalCursorStateChange(boolean state) { }
    @Override public void setTerminalShellPid(TerminalSession s, int pid) { }
    @Override public Integer getTerminalCursorStyle() { return null; }

    // TerminalViewClient. Return false for unhandled keys so the engine can process normal input.
    @Override public float onScale(float scale) { return scale; }
    @Override public void onSingleTapUp(MotionEvent e) { if (terminalView != null) terminalView.requestFocus(); }
    @Override public boolean shouldBackButtonBeMappedToEscape() { return false; }
    @Override public boolean shouldEnforceCharBasedInput() { return false; }
    @Override public boolean shouldUseCtrlSpaceWorkaround() { return false; }
    @Override public boolean isTerminalViewSelected() { return true; }
    @Override public void copyModeChanged(boolean copyMode) { }
    @Override public boolean onKeyDown(int keyCode, KeyEvent e, TerminalSession s) { return false; }
    @Override public boolean onKeyUp(int keyCode, KeyEvent e) { return false; }
    @Override public boolean onLongPress(MotionEvent event) { return false; }
    @Override public boolean readControlKey() { return controlKeyLatched; }
    @Override public boolean readAltKey() { return false; }
    @Override public boolean readShiftKey() { return false; }
    @Override public boolean readFnKey() { return false; }
    @Override public boolean onCodePoint(int codePoint, boolean ctrlDown, TerminalSession s) {
        if (controlKeyLatched && ctrlDown) controlKeyLatched = false;
        return false;
    }
    @Override public void onEmulatorSet() { }
    @Override public void logError(String tag, String message) { android.util.Log.e("Ncrox", tag + ": " + message); }
    @Override public void logWarn(String tag, String message) { android.util.Log.w("Ncrox", tag + ": " + message); }
    @Override public void logInfo(String tag, String message) { android.util.Log.i("Ncrox", tag + ": " + message); }
    @Override public void logDebug(String tag, String message) { android.util.Log.d("Ncrox", tag + ": " + message); }
    @Override public void logVerbose(String tag, String message) { android.util.Log.v("Ncrox", tag + ": " + message); }
    @Override public void logStackTraceWithMessage(String tag, String message, Exception e) { android.util.Log.e("Ncrox", tag + ": " + message, e); }
    @Override public void logStackTrace(String tag, Exception e) { android.util.Log.e("Ncrox", tag, e); }
}
