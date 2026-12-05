package com.manjutalk.app;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.Environment;
import android.os.Handler;
import android.os.Looper;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.EditText;
import android.widget.HorizontalScrollView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.SeekBar;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * ManjuTalk — on-device Japanese speech synthesis.
 *
 * The UI is built programmatically so the app needs no third-party
 * dependencies and builds with nothing but the Android SDK.
 */
public class MainActivity extends Activity {

    // ---- palette (matches the web studio) ----
    private static final int BG = Color.parseColor("#14121a");
    private static final int PANEL = Color.parseColor("#1d1a25");
    private static final int PANEL2 = Color.parseColor("#262130");
    private static final int LINE = Color.parseColor("#332c40");
    private static final int TEXT = Color.parseColor("#efeaf7");
    private static final int MUTED = Color.parseColor("#9a8fb0");
    private static final int ACCENT = Color.parseColor("#ffb454");
    private static final int ACCENT2 = Color.parseColor("#ff7a9c");
    private static final int GOOD = Color.parseColor("#7ee0b8");

    private EditText textInput;
    private TextView statusView;
    private TextView durationView;
    private TextView pitchView;
    private TextView readingView;
    private Button playButton;
    private Button saveButton;
    private SeekBar speedBar;
    private SeekBar pitchBar;
    private SeekBar intonationBar;
    private SeekBar volumeBar;
    private android.widget.Spinner voiceSpinner;
    private LinearLayout styleRow;

    private PyObject glue;

    /** Lazily start the embedded Python interpreter and import the glue module. */
    private PyObject glue() {
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(this));
        }
        if (glue == null) {
            glue = Python.getInstance().getModule("manjutalk.jni_glue");
        }
        return glue;
    }

    private static float[] toFloats(PyObject list) {
        if (list == null) return new float[0];
        List<PyObject> items = list.asList();
        float[] out = new float[items.size()];
        for (int i = 0; i < out.length; i++) out[i] = items.get(i).toFloat();
        return out;
    }

    private String selectedStyle = "neutral";
    private String currentReading = "";
    private float[] currentPitch = new float[0];
    private float currentDuration = 0f;
    private final List<Button> styleButtons = new ArrayList<>();

    private MediaPlayer player;
    private boolean isPlaying = false;
    private byte[] lastWav;
    private String lastWavName;

    private final ExecutorService pool = Executors.newSingleThreadExecutor();
    private final Handler ui = new Handler(Looper.getMainLooper());

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        setTitle("ManjuTalk");
        buildUi();
    }

    // ------------------------------------------------------------------
    // UI
    // ------------------------------------------------------------------
    private void buildUi() {
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(BG);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(16), dp(16), dp(16), dp(24));
        scroll.addView(root);

        // header
        LinearLayout header = new LinearLayout(this);
        header.setOrientation(LinearLayout.VERTICAL);
        TextView title = new TextView(this);
        title.setText("🥮 ManjuTalk");
        title.setTextColor(TEXT);
        title.setTextSize(24);
        header.addView(title);
        statusView = new TextView(this);
        statusView.setText("自前フォルマント合成エンジン");
        statusView.setTextColor(MUTED);
        statusView.setTextSize(12);
        header.addView(statusView);
        root.addView(header, lp(-1, -2, 0, 0, 0, 12));

        // text input
        textInput = new EditText(this);
        textInput.setText("こんにちは、まんじゅうトークです。^ きょうは//いい天気ですね！");
        textInput.setTextColor(TEXT);
        textInput.setTextSize(17);
        textInput.setTextColor(TEXT);
        textInput.setHintTextColor(MUTED);
        textInput.setBackground(gradientPanel());
        textInput.setPadding(dp(12), dp(12), dp(12), dp(12));
        textInput.setMinLines(3);
        textInput.setGravity(Gravity.TOP | Gravity.START);
        textInput.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        root.addView(textInput, lp(-1, dp(130), 0, 0, 0, 10));

        // control symbols
        HorizontalScrollView symScroll = new HorizontalScrollView(this);
        symScroll.setHorizontalScrollBarEnabled(false);
        LinearLayout symRow = new LinearLayout(this);
        symRow.setOrientation(LinearLayout.HORIZONTAL);
        String[][] symbols = {
                {"^", "^"}, {"_", "_"}, {"*", "*"}, {"~", "~"},
                {"/", " /"}, {"//", " //"}, {"|", " |"}, {"[3]", " [3]"}
        };
        for (String[] s : symbols) {
            Button b = chip(s[1]);
            final String ins = s[0];
            b.setOnClickListener(v -> {
                int start = Math.max(0, textInput.getSelectionStart());
                textInput.getText().insert(start, ins);
            });
            symRow.addView(b, lp(-2, dp(36), 0, 0, 6, 0));
        }
        symScroll.addView(symRow);
        root.addView(symScroll, lp(-1, -2, 0, 0, 0, 8));

        TextView help = new TextView(this);
        help.setText("^ アクセント核  _ 無声化  * 強調  ~ 伸長  / // ポーズ  [n] 無音");
        help.setTextColor(MUTED);
        help.setTextSize(11);
        root.addView(help, lp(-1, -2, 0, 0, 0, 12));

        // voice selector
        LinearLayout voiceRow = new LinearLayout(this);
        voiceRow.setOrientation(LinearLayout.HORIZONTAL);
        voiceRow.setGravity(Gravity.CENTER_VERTICAL);
        TextView voiceLabel = sectionLabel("声");
        voiceRow.addView(voiceLabel, lp(-2, -2, 0, 0, 10, 0));
        voiceSpinner = new android.widget.Spinner(this);
        String[] voices = {"あんず", "くろ", "むぎ", "たま", "すず", "りつ", "よみ"};
        android.widget.ArrayAdapter<String> ad = new android.widget.ArrayAdapter<>(
                this, android.R.layout.simple_spinner_dropdown_item, voices);
        voiceSpinner.setAdapter(ad);
        voiceRow.addView(voiceSpinner, lp(0, -2, 1, 0, 0, 0));
        root.addView(voiceRow, lp(-1, -2, 0, 0, 0, 10));

        // styles
        root.addView(sectionLabel("感情スタイル"), lp(-1, -2, 0, 0, 0, 6));
        HorizontalScrollView styleScroll = new HorizontalScrollView(this);
        styleScroll.setHorizontalScrollBarEnabled(false);
        styleRow = new LinearLayout(this);
        styleRow.setOrientation(LinearLayout.HORIZONTAL);
        String[][] styles = {
                {"neutral", "ふつう"}, {"happy", "うれしい"}, {"angry", "おこ"},
                {"sad", "かなしい"}, {"sleepy", "ねむい"}, {"shout", "さけぶ"},
                {"whisper", "ささやき"}, {"yukkuri", "ゆっくり"}, {"excited", "わくわく"}
        };
        for (String[] s : styles) {
            Button b = chip(s[1]);
            b.setTag(s[0]);
            b.setOnClickListener(v -> selectStyle(s[0]));
            if ("neutral".equals(s[0])) b.setTextColor(ACCENT);
            styleButtons.add(b);
            styleRow.addView(b, lp(-2, dp(38), 0, 0, 6, 0));
        }
        styleScroll.addView(styleRow);
        root.addView(styleScroll, lp(-1, -2, 0, 0, 0, 14));

        // sliders
        speedBar = addSlider(root, "速さ", 0.4f, 2.0f, 1.0f);
        pitchBar = addSlider(root, "高さ", 0.6f, 1.5f, 1.0f);
        intonationBar = addSlider(root, "抑揚", 0.0f, 2.0f, 1.0f);
        volumeBar = addSlider(root, "音量", 0.2f, 1.6f, 1.0f);

        // buttons
        LinearLayout actions = new LinearLayout(this);
        actions.setOrientation(LinearLayout.HORIZONTAL);
        actions.setGravity(Gravity.START);
        playButton = primaryButton("▶ 再生");
        playButton.setOnClickListener(v -> onPlay());
        actions.addView(playButton, lp(-2, dp(48), 0, 0, 10, 0));
        Button stopButton = secondaryButton("■ 停止");
        stopButton.setOnClickListener(v -> stopPlayback());
        actions.addView(stopButton, lp(-2, dp(48), 0, 0, 10, 0));
        saveButton = secondaryButton("⭳ 保存");
        saveButton.setOnClickListener(v -> onSave());
        actions.addView(saveButton, lp(-2, dp(48), 0, 0, 0, 0));
        root.addView(actions, lp(-1, -2, 0, 2, 0, 12));

        durationView = new TextView(this);
        durationView.setTextColor(MUTED);
        durationView.setTextSize(12);
        root.addView(durationView, lp(-1, -2, 0, 0, 0, 12));

        // analysis panel
        root.addView(sectionLabel("解析"), lp(-1, -2, 0, 0, 0, 6));
        readingView = new TextView(this);
        readingView.setTextColor(MUTED);
        readingView.setTextSize(12);
        readingView.setTypeface(android.graphics.Typeface.MONOSPACE);
        readingView.setBackground(gradientPanel());
        readingView.setPadding(dp(12), dp(12), dp(12), dp(12));
        readingView.setText("—");
        root.addView(readingView, lp(-1, -2, 0, 0, 0, 14));

        // pitch visualisation
        root.addView(sectionLabel("ピッチ曲線"), lp(-1, -2, 0, 0, 0, 6));
        pitchView = new TextView(this);
        pitchView.setTextColor(ACCENT2);
        pitchView.setTextSize(11);
        pitchView.setBackground(gradientPanel());
        pitchView.setPadding(dp(10), dp(8), dp(10), dp(8));
        pitchView.setGravity(Gravity.CENTER);
        pitchView.setText("再生すると表示されます");
        root.addView(pitchView, lp(-1, dp(70), 0, 0, 0, 0));

        setContentView(scroll);
    }

    private TextView sectionLabel(String text) {
        TextView t = new TextView(this);
        t.setText(text);
        t.setTextColor(ACCENT);
        t.setTextSize(13);
        return t;
    }

    private SeekBar addSlider(LinearLayout parent, String label, float min, float max, float def) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.VERTICAL);
        TextView name = new TextView(this);
        name.setText(label);
        name.setTextColor(MUTED);
        name.setTextSize(12);
        row.addView(name);
        SeekBar bar = new SeekBar(this);
        bar.setMax(100);
        bar.setProgress((int) ((def - min) / (max - min) * 100));
        row.addView(bar);
        parent.addView(row, lp(-1, -2, 0, 0, 0, 4));
        return bar;
    }

    private static float sliderValue(SeekBar bar, float min, float max) {
        return min + (max - min) * (bar.getProgress() / 100f);
    }

    private Button chip(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextSize(12);
        b.setTextColor(TEXT);
        b.setBackgroundColor(PANEL2);
        b.setPadding(dp(10), 0, dp(10), 0);
        return b;
    }

    private Button primaryButton(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(Color.parseColor("#241a12"));
        b.setTextSize(15);
        b.setBackgroundColor(ACCENT);
        return b;
    }

    private Button secondaryButton(String text) {
        Button b = new Button(this);
        b.setText(text);
        b.setAllCaps(false);
        b.setTextColor(TEXT);
        b.setTextSize(14);
        b.setBackgroundColor(PANEL2);
        return b;
    }

    private android.graphics.drawable.Drawable gradientPanel() {
        android.graphics.drawable.GradientDrawable g = new android.graphics.drawable.GradientDrawable();
        g.setColor(PANEL);
        g.setCornerRadius(dp(12));
        g.setStroke(dp(1), LINE);
        return g;
    }

    private void selectStyle(String id) {
        selectedStyle = id;
        for (Button b : styleButtons) {
            boolean on = id.equals(b.getTag());
            b.setTextColor(on ? ACCENT : MUTED);
        }
    }

    // ------------------------------------------------------------------
    // Actions
    // ------------------------------------------------------------------
    private static final String[] VOICE_IDS = {"anzu", "kuro", "mugi", "tama", "suzu", "ritsu", "yomi"};

    private void onPlay() {
        String text = textInput.getText().toString().trim();
        if (text.isEmpty()) {
            toast("テキストを入力してください");
            return;
        }
        stopPlayback();
        setBusy(true, "合成中…");
        String voice = VOICE_IDS[voiceSpinner.getSelectedItemPosition()];
        float speed = sliderValue(speedBar, 0.4f, 2.0f);
        float pitch = sliderValue(pitchBar, 0.6f, 1.5f);
        float intonation = sliderValue(intonationBar, 0.0f, 2.0f);
        float volume = sliderValue(volumeBar, 0.2f, 1.6f);

        pool.execute(() -> {
            long t0 = System.currentTimeMillis();
            try {
                PyObject g = glue();
                float[] audio = toFloats(g.callAttr("synthesize_flat", text, voice,
                        selectedStyle, speed, pitch, intonation, volume));
                String reading = g.callAttr("reading", text).toString();
                float[] pitchCurve = toFloats(g.callAttr("pitch_curve", text));
                if (audio == null || audio.length == 0) {
                    ui.post(() -> setBusy(false, "合成できませんでした"));
                    return;
                }
                byte[] wav = WavEncoder.encode(audio, 24000);
                double dur = audio.length / 24000.0;
                long ms = System.currentTimeMillis() - t0;
                lastWav = wav;
                lastWavName = "manjutalk-" + System.currentTimeMillis() + ".wav";
                currentReading = reading;
                currentPitch = pitchCurve;
                currentDuration = (float) dur;
                ui.post(() -> {
                    setBusy(false, String.format("合成完了 · %.2fs を %dms で生成", dur, ms));
                    durationView.setText(String.format("%.2f 秒 / %d サンプル", dur, audio.length));
                    readingView.setText(reading);
                    pitchView.setText(pitchAscii(pitchCurve));
                    startPlayback(wav);
                });
            } catch (Throwable e) {
                ui.post(() -> setBusy(false, "エラー: " + e.getMessage()));
            }
        });
    }

    private void startPlayback(byte[] wav) {
        try {
            File f = File.createTempFile("manjutalk", ".wav", getCacheDir());
            try (OutputStream os = new FileOutputStream(f)) {
                os.write(wav);
            }
            player = new MediaPlayer();
            player.setDataSource(f.getAbsolutePath());
            player.prepare();
            player.setOnCompletionListener(mp -> {
                isPlaying = false;
                playButton.setText("▶ 再生");
            });
            player.start();
            isPlaying = true;
            playButton.setText("⏸ 再生中");
        } catch (IOException e) {
            toast("再生エラー: " + e.getMessage());
        }
    }

    private void stopPlayback() {
        if (player != null) {
            try {
                if (player.isPlaying()) player.stop();
            } catch (IllegalStateException ignored) {
            }
            player.release();
            player = null;
        }
        isPlaying = false;
        if (playButton != null) playButton.setText("▶ 再生");
    }

    private void onSave() {
        if (lastWav == null) {
            toast("先に合成してください");
            return;
        }
        try {
            File dir;
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q) {
                dir = new File(getExternalFilesDir(Environment.DIRECTORY_MUSIC), "");
            } else {
                dir = new File(Environment.getExternalStoragePublicDirectory(
                        Environment.DIRECTORY_MUSIC), "ManjuTalk");
            }
            if (!dir.exists() && !dir.mkdirs()) throw new IOException("mkdir failed");
            File out = new File(dir, lastWavName);
            try (OutputStream os = new FileOutputStream(out)) {
                os.write(lastWav);
            }
            toast("保存しました: " + out.getAbsolutePath());
            // hand the file to other apps
            Intent share = new Intent(Intent.ACTION_SEND);
            share.setType("audio/wav");
            share.putExtra(Intent.EXTRA_STREAM, Uri.fromFile(out));
            share.putExtra(Intent.EXTRA_TEXT, "ManjuTalk で合成した音声");
        } catch (Exception e) {
            toast("保存エラー: " + e.getMessage());
        }
    }

    private void setBusy(boolean busy, String status) {
        playButton.setEnabled(!busy);
        statusView.setText(status);
        statusView.setTextColor(busy ? MUTED : GOOD);
    }

    private void toast(String msg) {
        Toast.makeText(this, msg, Toast.LENGTH_SHORT).show();
    }

    private String pitchAscii(float[] curve) {
        if (curve == null || curve.length < 4) return "—";
        String blocks = "▁▂▃▄▅▆▇█";
        float lo = Float.MAX_VALUE, hi = -Float.MAX_VALUE;
        for (float v : curve) {
            if (v > 0) {
                lo = Math.min(lo, v);
                hi = Math.max(hi, v);
            }
        }
        if (hi <= lo) return "—";
        int cols = 40;
        StringBuilder sb = new StringBuilder();
        for (int i = 0; i < cols; i++) {
            int idx = (int) ((long) i * curve.length / cols);
            float v = curve[idx];
            if (v <= 0) {
                sb.append(' ');
                continue;
            }
            int level = Math.round((v - lo) / (hi - lo) * (blocks.length() - 1));
            sb.append(blocks.charAt(Math.max(0, Math.min(blocks.length() - 1, level))));
        }
        return sb.toString();
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private static LinearLayout.LayoutParams lp(int w, int h, int weight,
                                                int mt, int mr, int mb) {
        LinearLayout.LayoutParams p = new LinearLayout.LayoutParams(
                w == -1 ? LinearLayout.LayoutParams.MATCH_PARENT
                        : w == -2 ? LinearLayout.LayoutParams.WRAP_CONTENT : w,
                h == -1 ? LinearLayout.LayoutParams.MATCH_PARENT
                        : h == -2 ? LinearLayout.LayoutParams.WRAP_CONTENT : h);
        p.weight = weight;
        return p;
    }

    @Override
    protected void onDestroy() {
        stopPlayback();
        pool.shutdownNow();
        super.onDestroy();
    }
}
