package app.phigrosautoplay;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.ActivityInfo;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Rect;
import android.graphics.drawable.RippleDrawable;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputMethodManager;
import android.widget.Button;
import android.widget.EditText;
import android.widget.ImageButton;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import android.widget.Switch;
import android.widget.TextView;

import com.chaquo.python.PyObject;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.function.IntConsumer;

public final class StudyActivity extends Activity {
    static final String PLAN = "plan";
    private static final String TOUCH_DOTS = "studyTouchDots";
    private static final String CHORD_HINTS = "studyChordHints";
    private static final String PREVIEW_SPEED = "studyPreviewSpeed";
    private static final String[] TOUCH_STYLES = {"圈 + 叉", "半透明圆点"};
    private static final String[] TYPES = {"", "蓝键", "黄键", "长按", "红键"};
    private static final int TRAIL_MS = 420;
    private static final int PREVIEW_FRAME_MS = 33;
    private static final int MIN_SPEED = 50, MAX_SPEED = 100, SPEED_STEP = 5;
    private static final ExecutorService READER = Executors.newSingleThreadExecutor();

    record Note(int combo, int time, int type, float x, float y, int line, int pointer, int anchor,
                String mode, List<String> reasons) { }

    private static final class Study {
        final String algorithm;
        final boolean mirrored;
        final List<Note> notes = new ArrayList<>();
        final Map<Integer, List<Integer>> shared = new HashMap<>();
        final StudyTimeline timeline;

        Study(File plan, File metadata) throws Exception {
            JSONObject root = new JSONObject(new String(Files.readAllBytes(metadata.toPath()), StandardCharsets.UTF_8));
            algorithm = root.getString("algorithm");
            mirrored = root.getBoolean("mirrored");
            JSONArray rows = root.getJSONArray("notes");
            for (int i = 0; i < rows.length(); i++) {
                JSONArray row = rows.getJSONArray(i);
                List<String> reasons = new ArrayList<>();
                JSONArray values = row.getJSONArray(8);
                for (int j = 0; j < values.length(); j++) reasons.add(values.getString(j));
                Note note = new Note(i + 1, row.getInt(0), row.getInt(1), (float) row.getDouble(2),
                        (float) row.getDouble(3), row.getInt(4), row.optInt(5, -1),
                        row.getInt(6), row.getString(7), reasons);
                if (note.type <= 0 || note.type >= TYPES.length || !Float.isFinite(note.x)
                        || !Float.isFinite(note.y) || (i > 0 && note.time < notes.get(i - 1).time)) {
                    throw new IOException("诊断音符数据无效");
                }
                notes.add(note);
                if (note.mode.startsWith("chain") || note.mode.equals("flick")) {
                    shared.computeIfAbsent(note.pointer, ignored -> new ArrayList<>()).add(note.combo);
                }
            }
            if (notes.isEmpty()) throw new IOException("诊断中没有音符");
            timeline = new StudyTimeline(plan);
        }

        String label() {
            return PlanCache.SMART.equals(algorithm) ? "智能" : PlanCache.algorithmLabel(algorithm);
        }

        List<Note> nearby(int combo, int begin, int end) {
            int time = notes.get(combo - 1).time;
            if (time < begin || time > end) return Collections.emptyList();
            int first = combo - 1, last = combo;
            while (first > 0 && combo - first < 5 && notes.get(first - 1).time >= begin) first--;
            while (last < notes.size() && last - combo < 4 && notes.get(last).time <= end) last++;
            return notes.subList(first, last);
        }

        int nearestCombo(int time, int previous) {
            int lo = 0, hi = notes.size();
            while (lo < hi) {
                int mid = (lo + hi) / 2;
                if (notes.get(mid).time < time) lo = mid + 1;
                else hi = mid;
            }
            int best = Math.min(lo, notes.size() - 1);
            if (lo > 0 && (long) time - notes.get(lo - 1).time <= (long) notes.get(best).time - time) {
                best = lo - 1;
            }
            return notes.get(previous - 1).time == notes.get(best).time ? previous : best + 1;
        }
    }

    private record Traces(Study primary, Study comparison, int begin, int end,
                          List<StudyTimeline.Stroke> original, List<StudyTimeline.Stroke> alternate) { }

    private EditText comboInput;
    private Button go, previous, next, compare, play, touchDisplay;
    private ImageButton rotate;
    private LinearLayout diagnosticBody, controls, navigation, transport, plots, primaryCard;
    private boolean landscapeRequested;
    private TextView detail, error, currentLabel, currentSummary, compareLabel, compareSummary;
    private TextView songTime, localTime, touchLegend, speedLabel;
    private SeekBar songScrub, localScrub, speedScrub;
    private StudyPlot currentPlot, comparePlot;
    private File directory;
    private Study current, comparison;
    private int combo = 1;
    private boolean comparing;
    private boolean touchDots;
    private volatile int frameRequest;
    private int songBegin, songEnd, frameMs, localCenter, localBegin;
    private final Handler previewHandler = new Handler(Looper.getMainLooper());
    private final Runnable nextPreviewFrame = this::advancePreview;
    private boolean previewPlaying;
    private int previewSpeed;
    private double previewStartMs;
    private long previewStartedAt;
    // 仅在 READER 线程上访问。
    private PyObject pythonScene;
    private int sceneEnd;
    private Traces traces;
    private boolean sceneUnavailable;

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        AppUi ui = new AppUi(this);
        LinearLayout page = ui.screen(this, "规划诊断", true);
        setTitle("规划诊断");
        File plan = PlanCache.find(this, getIntent().getStringExtra(PLAN));
        if (plan == null || !PlanCache.hasStudy(this, plan)) {
            ui.add(page, ui.text("诊断数据不可用。重新选谱并规划即可生成。", 15, AppUi.MUTED, false), 16);
            return;
        }
        directory = PlanCache.studyDirectory(this, plan);
        SharedPreferences settings = SettingsActivity.preferences(this);
        if (state != null) combo = state.getInt("combo", 1);
        landscapeRequested = state != null && state.getBoolean("landscape");
        Integer restoredTime = state != null && state.containsKey("time") ? state.getInt("time") : null;
        int restoredCenter = restoredTime == null ? 0 : state.getInt("center", restoredTime);
        ui.add(page, ui.text(PlanCache.name(this, plan), 15, AppUi.MUTED, false), 6);

        controls = ui.card();
        navigation = new LinearLayout(this);
        navigation.setOrientation(LinearLayout.VERTICAL);
        LinearLayout search = new LinearLayout(this);
        comboInput = new EditText(this);
        comboInput.setSingleLine(true);
        comboInput.setTextSize(16);
        comboInput.setHint("输入 combo");
        comboInput.setContentDescription("谱面 combo 编号");
        comboInput.setTextColor(AppUi.TEXT);
        comboInput.setHintTextColor(AppUi.MUTED);
        comboInput.setInputType(InputType.TYPE_CLASS_NUMBER);
        comboInput.setImeOptions(EditorInfo.IME_ACTION_GO);
        comboInput.setSelectAllOnFocus(true);
        comboInput.setOnFocusChangeListener((field, focused) -> {
            if (focused) pausePreview();
        });
        comboInput.setMinHeight(ui.dp(49));
        comboInput.setPadding(ui.dp(12), 0, ui.dp(12), 0);
        comboInput.setBackground(AppUi.shape(0xFF102027, AppUi.LINE, ui.dp(12), ui.dp(1)));
        search.addView(comboInput, new LinearLayout.LayoutParams(0, -2, 1));
        go = ui.button("定位", this::jump);
        LinearLayout.LayoutParams goSize = new LinearLayout.LayoutParams(ui.dp(80), -2);
        goSize.leftMargin = ui.dp(8);
        search.addView(go, goSize);
        comboInput.setOnEditorActionListener((view, action, event) -> {
            if (action != EditorInfo.IME_ACTION_GO) return false;
            jump();
            return true;
        });
        ui.add(navigation, search, 0);
        LinearLayout steps = new LinearLayout(this);
        previous = ui.button("上一键", () -> select(combo - 1));
        next = ui.button("下一键", () -> select(combo + 1));
        ui.addEqual(steps, previous, 0);
        ui.addEqual(steps, next, 8);
        ui.add(navigation, steps, 8);
        detail = ui.text("正在读取规划…", 16, AppUi.TEXT, true);
        ui.add(navigation, detail, 11);
        ui.add(navigation, ui.text("编号按谱面音符的起始时刻排序。断连后可用音符时刻核对位置。",
                13, AppUi.MUTED, false), 5);
        ui.add(controls, navigation, 0);
        transport = new LinearLayout(this);
        transport.setOrientation(LinearLayout.VERTICAL);
        songTime = ui.text("整曲时间", 14, AppUi.TEXT, true);
        play = ui.button("播放", this::togglePreview);
        ui.buttonStyle(play, 0xFF25444A, AppUi.ACCENT);
        LinearLayout playback = new LinearLayout(this);
        playback.setGravity(Gravity.CENTER_VERTICAL);
        playback.addView(songTime, new LinearLayout.LayoutParams(0, -2, 1));
        LinearLayout.LayoutParams playSize = new LinearLayout.LayoutParams(ui.dp(74), -2);
        playSize.leftMargin = ui.dp(8);
        playback.addView(play, playSize);
        ui.add(transport, playback, 0);
        songScrub = scrubber(progress -> seekSong(fromSongProgress(progress)), true);
        ui.add(transport, songScrub, 2);
        localTime = ui.text("附近微调", 13, AppUi.MUTED, false);
        ui.add(transport, localTime, 3);
        localScrub = scrubber(progress -> positionFrame(localBegin + progress), true);
        ui.add(transport, localScrub, 2);
        LinearLayout speedRow = new LinearLayout(this);
        speedRow.setGravity(Gravity.CENTER_VERTICAL);
        speedLabel = ui.text("", 14, AppUi.TEXT, true);
        speedRow.addView(speedLabel, new LinearLayout.LayoutParams(-2, -2));
        speedScrub = scrubber(step -> setPreviewSpeed(MIN_SPEED + step * SPEED_STEP), false);
        speedScrub.setMax((MAX_SPEED - MIN_SPEED) / SPEED_STEP);
        int savedSpeed = clamp(settings.getInt(PREVIEW_SPEED, MAX_SPEED), MIN_SPEED, MAX_SPEED);
        int savedStep = (savedSpeed - MIN_SPEED) / SPEED_STEP;
        previewSpeed = MIN_SPEED + savedStep * SPEED_STEP;
        speedScrub.setProgress(savedStep);
        updateSpeedLabel();
        speedRow.addView(speedScrub, new LinearLayout.LayoutParams(0, -2, 1));
        ui.add(transport, speedRow, 4);
        LinearLayout touchDisplayRow = new LinearLayout(this);
        touchDisplayRow.setGravity(Gravity.CENTER_VERTICAL);
        touchDisplayRow.addView(ui.text("触点显示", 14, AppUi.TEXT, true),
                new LinearLayout.LayoutParams(0, -2, 1));
        touchDisplay = ui.button(TOUCH_STYLES[0], this::chooseTouchDisplay);
        LinearLayout.LayoutParams touchSize = new LinearLayout.LayoutParams(-2, -2);
        touchSize.leftMargin = ui.dp(8);
        touchDisplayRow.addView(touchDisplay, touchSize);
        ui.add(transport, touchDisplayRow, 4);
        Switch chords = new Switch(this);
        chords.setText("双押提示");
        chords.setTextSize(14);
        chords.setTextColor(AppUi.TEXT);
        chords.setMinHeight(ui.dp(48));
        chords.setChecked(settings.getBoolean(CHORD_HINTS, true));
        ui.add(transport, chords, 0);
        ui.add(controls, transport, 10);

        plots = new LinearLayout(this);
        plots.setOrientation(LinearLayout.VERTICAL);
        currentLabel = ui.text("", 17, AppUi.TEXT, true);
        currentPlot = new StudyPlot(this);
        currentSummary = ui.text("", 14, AppUi.MUTED, false);
        rotate = new ImageButton(this);
        rotate.setImageResource(R.drawable.ic_study_rotate);
        rotate.setScaleType(ImageView.ScaleType.CENTER_INSIDE);
        int iconPadding = ui.dp(11);
        rotate.setPadding(iconPadding, iconPadding, iconPadding, iconPadding);
        rotate.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33FFFFFF),
                AppUi.shape(0xFF22353D, AppUi.LINE, ui.dp(12), ui.dp(1)), null));
        rotate.setOnClickListener(view -> setPreviewOrientation(!landscapeRequested));
        updateRotationLabel();
        primaryCard = addPlot(ui, plots, currentLabel, currentPlot, currentSummary, rotate);
        touchLegend = ui.text("", 13, AppUi.MUTED, false);
        ui.add(plots, touchLegend, 7);
        compare = ui.button("对照保守", this::chooseComparison);
        ui.add(plots, compare, 10);

        compareLabel = ui.text("", 17, AppUi.TEXT, true);
        comparePlot = new StudyPlot(this);
        compareSummary = ui.text("", 14, AppUi.MUTED, false);
        LinearLayout comparisonCard = addPlot(ui, plots, compareLabel, comparePlot, compareSummary, null);
        comparisonCard.setVisibility(View.GONE);
        updateTouchDisplay(SettingsActivity.preferences(this).getBoolean(TOUCH_DOTS, false));
        setChordHints(chords.isChecked());
        chords.setOnCheckedChangeListener((view, checked) -> {
            settings.edit().putBoolean(CHORD_HINTS, checked).apply();
            setChordHints(checked);
        });
        error = ui.text("", 14, 0xFFFFBCAB, false);
        error.setVisibility(View.GONE);
        ui.add(plots, error, 10);
        diagnosticBody = new LinearLayout(this);
        diagnosticBody.setGravity(Gravity.TOP);
        diagnosticBody.addView(controls);
        diagnosticBody.addView(plots);
        ui.add(page, diagnosticBody, 15);
        layoutOrientation(getResources().getConfiguration());
        if (landscapeRequested) setPreviewOrientation(true);
        page.setFocusableInTouchMode(true);
        page.requestFocus();
        refreshControls();

        READER.execute(() -> {
            try {
                Study loaded = new Study(plan, new File(directory, "notes.json"));
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    current = loaded;
                    currentLabel.setText(loaded.label() + (loaded.mirrored ? " · 镜像" : ""));
                    if (!PlanCache.SMART.equals(loaded.algorithm)) compare.setText("选择对照算法");
                    songBegin = Math.min(0, Math.min(loaded.notes.get(0).time, loaded.timeline.firstTime));
                    songEnd = Math.max(0, Math.max(loaded.notes.get(loaded.notes.size() - 1).time,
                            loaded.timeline.lastTime));
                    if (restoredTime == null) {
                        select(Math.max(1, Math.min(combo, loaded.notes.size())));
                    } else {
                        songEnd = Math.max(songEnd, restoredTime);
                        updateCombo(Math.max(1, Math.min(combo, loaded.notes.size())));
                        localCenter = clamp(restoredCenter, songBegin, songEnd);
                        positionFrame(restoredTime);
                    }
                });
            } catch (Exception e) {
                showFailure("无法读取这份诊断。请重新选择原谱面并规划。", e);
            }
        });
    }

    private SeekBar scrubber(IntConsumer seek, boolean pauseForSeek) {
        SeekBar bar = new SeekBar(this);
        bar.setProgressTintList(AppUi.SLIDER_TINT);
        bar.setThumbTintList(AppUi.SLIDER_TINT);
        bar.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onStartTrackingTouch(SeekBar bar) {
                if (pauseForSeek) pausePreview();
            }
            @Override public void onStopTrackingTouch(SeekBar bar) { }
            @Override public void onProgressChanged(SeekBar bar, int progress, boolean fromUser) {
                if (fromUser && bar.isEnabled() && current != null) {
                    if (pauseForSeek) pausePreview();
                    seek.accept(progress);
                }
            }
        });
        return bar;
    }

    private LinearLayout addPlot(AppUi ui, LinearLayout page, TextView title, StudyPlot plot,
                                 TextView summary, ImageButton rotateButton) {
        LinearLayout card = ui.card();
        card.setPadding(ui.dp(8), card.getPaddingTop(), ui.dp(8), card.getPaddingBottom());
        if (rotateButton == null) {
            ui.add(card, title, 0);
        } else {
            LinearLayout header = new LinearLayout(this);
            header.setGravity(Gravity.CENTER_VERTICAL);
            header.addView(title, new LinearLayout.LayoutParams(0, -2, 1));
            header.addView(rotateButton, new LinearLayout.LayoutParams(ui.dp(48), ui.dp(48)));
            ui.add(card, header, 0);
        }
        ui.add(card, plot, 8);
        ui.add(card, summary, 8);
        ui.add(page, card, 12);
        return card;
    }

    private void chooseTouchDisplay() {
        new AlertDialog.Builder(this)
                .setTitle("触点显示")
                .setSingleChoiceItems(TOUCH_STYLES, touchDots ? 1 : 0, (dialog, index) -> {
                    boolean dots = index == 1;
                    SettingsActivity.preferences(this).edit().putBoolean(TOUCH_DOTS, dots).apply();
                    updateTouchDisplay(dots);
                    dialog.dismiss();
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void updateTouchDisplay(boolean dots) {
        touchDots = dots;
        touchDisplay.setText(TOUCH_STYLES[dots ? 1 : 0]);
        touchDisplay.setContentDescription("触点显示，" + touchDisplay.getText());
        currentPlot.setTouchDots(dots);
        comparePlot.setTouchDots(dots);
        String touchHelp = dots ? "半透明圆点标出当前按住的位置，松手后淡出。"
                : "小圆点是按下，× 是抬起，空心圆是此刻的触点。";
        touchLegend.setText(touchHelp + "红色阴影为噪域，青色边框为减算区域。");
    }

    private void setChordHints(boolean enabled) {
        currentPlot.setChordHints(enabled);
        comparePlot.setChordHints(enabled);
    }

    private void setPreviewOrientation(boolean landscape) {
        landscapeRequested = landscape;
        updateRotationLabel();
        setRequestedOrientation(landscape ? ActivityInfo.SCREEN_ORIENTATION_SENSOR_LANDSCAPE
                : ActivityInfo.SCREEN_ORIENTATION_PORTRAIT);
    }

    private void updateRotationLabel() {
        rotate.setContentDescription(landscapeRequested ? "切换到竖屏" : "切换到横屏");
    }

    @Override
    public void onConfigurationChanged(Configuration configuration) {
        super.onConfigurationChanged(configuration);
        if (diagnosticBody == null) return;
        layoutOrientation(configuration);
        View target = configuration.orientation == Configuration.ORIENTATION_LANDSCAPE ? transport : rotate;
        target.post(() -> target.requestRectangleOnScreen(
                new Rect(0, 0, target.getWidth(), Math.min(target.getHeight(), new AppUi(this).dp(48))), true));
    }

    private void layoutOrientation(Configuration configuration) {
        boolean landscape = configuration.orientation == Configuration.ORIENTATION_LANDSCAPE;
        AppUi ui = new AppUi(this);
        diagnosticBody.setOrientation(landscape ? LinearLayout.HORIZONTAL : LinearLayout.VERTICAL);
        controls.setLayoutParams(landscape ? new LinearLayout.LayoutParams(0, -2, 1)
                : new LinearLayout.LayoutParams(-1, -2));
        float plotWeight = configuration.screenWidthDp >= 720 ? 2.55f : 1.8f;
        LinearLayout.LayoutParams plotSize = landscape ? new LinearLayout.LayoutParams(0, -2, plotWeight)
                : new LinearLayout.LayoutParams(-1, -2);
        plotSize.leftMargin = landscape ? ui.dp(12) : 0;
        plots.setLayoutParams(plotSize);
        controls.bringChildToFront(landscape ? navigation : transport);
        setTopMargin(navigation, landscape ? ui.dp(12) : 0);
        setTopMargin(transport, landscape ? 0 : ui.dp(10));
        setTopMargin(primaryCard, landscape ? 0 : ui.dp(12));
    }

    private static void setTopMargin(View view, int margin) {
        LinearLayout.LayoutParams size = (LinearLayout.LayoutParams) view.getLayoutParams();
        size.topMargin = margin;
        view.setLayoutParams(size);
    }

    @Override
    protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putInt("combo", combo);
        state.putBoolean("landscape", landscapeRequested);
        if (current != null) {
            state.putInt("time", frameMs);
            state.putInt("center", localCenter);
        }
    }

    @Override
    protected void onPause() {
        pausePreview();
        super.onPause();
    }

    @Override
    protected void onDestroy() {
        pausePreview();
        frameRequest++;
        super.onDestroy();
    }

    private void refreshControls() {
        boolean ready = current != null;
        go.setEnabled(ready);
        comboInput.setEnabled(ready);
        previous.setEnabled(ready && combo > 1);
        next.setEnabled(ready && combo < current.notes.size());
        songScrub.setEnabled(ready);
        speedScrub.setEnabled(ready);
        boolean fineTune = ready && !previewPlaying;
        localScrub.setEnabled(fineTune);
        localTime.setEnabled(fineTune);
        localTime.setTextColor(fineTune ? AppUi.MUTED : AppUi.DISABLED);
        play.setEnabled(ready && songEnd > songBegin);
        compare.setEnabled(ready && !comparing
                && (comparison == null || !PlanCache.SMART.equals(current.algorithm)));
    }

    private void jump() {
        if (current == null) return;
        try {
            int target = Integer.parseInt(comboInput.getText().toString().trim());
            if (!select(target)) return;
            comboInput.clearFocus();
            InputMethodManager keyboard = (InputMethodManager) getSystemService(INPUT_METHOD_SERVICE);
            keyboard.hideSoftInputFromWindow(comboInput.getWindowToken(), 0);
        } catch (NumberFormatException e) {
            comboInput.setError("输入 1 至 " + current.notes.size() + " 的编号");
        }
    }

    private boolean select(int target) {
        if (current == null || target < 1 || target > current.notes.size()) {
            if (current != null) comboInput.setError("输入 1 至 " + current.notes.size() + " 的编号");
            return false;
        }
        pausePreview();
        updateCombo(target);
        localCenter = current.notes.get(combo - 1).time;
        positionFrame(localCenter);
        return true;
    }

    private void updateCombo(int target) {
        combo = target;
        comboInput.setError(null);
        if (!comboInput.getText().toString().equals(Integer.toString(combo))) {
            comboInput.setText(Integer.toString(combo));
        }
        Note note = current.notes.get(combo - 1);
        int first = combo, last = combo;
        while (first > 1 && current.notes.get(first - 2).time == note.time) first--;
        while (last < current.notes.size() && current.notes.get(last).time == note.time) last++;
        String chord = last > first ? " · 同时 " + first + "–" + last : "";
        detail.setText("Combo " + combo + " / " + current.notes.size() + " · " + TYPES[note.type]
                + "\n" + timeLabel(note.time) + " · 判定线 " + note.line + chord);
        currentSummary.setText(summary(current, note));
        if (comparison != null) compareSummary.setText(summary(comparison, comparison.notes.get(combo - 1)));
        refreshControls();
    }

    private void seekSong(int time) {
        localCenter = time;
        followCombo(time);
        positionFrame(time);
    }

    private void followCombo(int time) {
        int nearest = current.nearestCombo(time, combo);
        if (nearest != combo) updateCombo(nearest);
    }

    private void togglePreview() {
        if (previewPlaying) {
            pausePreview();
            return;
        }
        if (current == null || songEnd <= songBegin) return;
        previewPlaying = true;
        previewStartedAt = -1;
        play.setText("暂停");
        refreshControls();
        seekSong(frameMs >= songEnd ? songBegin : frameMs);
    }

    private void pausePreview() {
        if (!previewPlaying) return;
        previewPlaying = false;
        previewHandler.removeCallbacks(nextPreviewFrame);
        play.setText("播放");
        syncScrubbers();
        refreshControls();
    }

    private void advancePreview() {
        if (!previewPlaying) return;
        int time = clamp(Math.round(previewPosition(SystemClock.uptimeMillis())), songBegin, songEnd);
        followCombo(time);
        // 让几帧共用已读取的触控区间，播放中再逐段刷新轨迹。
        if ((long) time - localCenter >= TRAIL_MS / 2) localCenter = time;
        positionFrame(time);
    }

    private void schedulePreview(long requestedAt) {
        if (!previewPlaying) return;
        if (frameMs >= songEnd) {
            pausePreview();
            return;
        }
        long now = SystemClock.uptimeMillis();
        if (previewStartedAt < 0) {
            previewStartedAt = now;
            previewStartMs = frameMs;
            requestedAt = now;
        }
        long finishAt = previewStartedAt + (long) Math.ceil((songEnd - previewStartMs) * 100 / previewSpeed);
        long nextAt = Math.min(finishAt, requestedAt + PREVIEW_FRAME_MS);
        previewHandler.postDelayed(nextPreviewFrame, Math.max(0, nextAt - now));
    }

    private double previewPosition(long now) {
        return previewStartMs + (now - previewStartedAt) * (previewSpeed / 100.0);
    }

    private void setPreviewSpeed(int percent) {
        if (percent == previewSpeed) return;
        boolean running = previewPlaying && previewStartedAt >= 0;
        if (running) {
            // 倍速切换从当前谱面时间接续，避免把已经过去的时间重按新倍速计算。
            long now = SystemClock.uptimeMillis();
            previewStartMs = Math.min(songEnd, previewPosition(now));
            previewStartedAt = now;
        }
        previewSpeed = percent;
        SettingsActivity.preferences(this).edit().putInt(PREVIEW_SPEED, percent).apply();
        updateSpeedLabel();
        if (running) advancePreview();
    }

    private void updateSpeedLabel() {
        String label = String.format(Locale.ROOT, "倍速 %.2f×", previewSpeed / 100.0);
        speedLabel.setText(label);
        speedScrub.setContentDescription(label);
    }

    private static int clamp(long value, int min, int max) {
        return (int) Math.min(max, Math.max(min, value));
    }

    private int fromSongProgress(int progress) {
        return (int) (songBegin + Math.round(((long) songEnd - songBegin)
                * (progress / (double) Math.max(1, songScrub.getMax()))));
    }

    private void positionFrame(int time) {
        frameMs = clamp(time, songBegin, songEnd);
        syncScrubbers();
        renderFrame();
    }

    private void syncScrubbers() {
        long duration = (long) songEnd - songBegin;
        int wholeMax = Math.max(1, (int) Math.min(Integer.MAX_VALUE, duration));
        songScrub.setMax(wholeMax);
        int wholeProgress = duration == 0 ? 0 :
                (int) Math.round(((long) frameMs - songBegin) * (double) wholeMax / duration);
        songScrub.setProgress(wholeProgress);
        String label = "整曲时间 " + timeLabel(frameMs) + " / " + timeLabel(songEnd);
        songTime.setText(label);
        songScrub.setContentDescription(label);

        if (previewPlaying) return;
        localBegin = clamp((long) localCenter - TRAIL_MS, songBegin, songEnd);
        int localEnd = clamp((long) localCenter + TRAIL_MS, songBegin, songEnd);
        localScrub.setMax(localEnd - localBegin);
        localScrub.setProgress(frameMs - localBegin);
        long delta = (long) frameMs - localCenter;
        String local = "附近微调 " + (delta > 0 ? "+" : "") + delta + " ms";
        localTime.setText(local);
        localScrub.setContentDescription(local);
    }

    private void renderFrame() {
        previewHandler.removeCallbacks(nextPreviewFrame);
        long requestedAt = SystemClock.uptimeMillis();
        Study primary = current, secondary = comparison;
        int selected = combo, time = frameMs;
        Note note = primary.notes.get(selected - 1);
        int begin = clamp((long) localCenter - TRAIL_MS, Integer.MIN_VALUE, Integer.MAX_VALUE);
        int end = clamp((long) localCenter + TRAIL_MS, Integer.MIN_VALUE, Integer.MAX_VALUE);
        int request = ++frameRequest;
        Context context = getApplicationContext();
        READER.execute(() -> {
            if (request != frameRequest) return;
            try {
                Traces window = readTraces(primary, secondary, begin, end);
                if (request != frameRequest) return;
                StudyScene frame = readScene(context, primary.mirrored, time, selected);
                int chartEnd = sceneEnd;
                runOnUiThread(() -> {
                    if (request != frameRequest || isDestroyed()) return;
                    if (chartEnd > songEnd) {
                        songEnd = chartEnd;
                        syncScrubbers();
                        refreshControls();
                    }
                    currentPlot.display(primary.nearby(selected, begin, end), note, window.original);
                    currentPlot.displayScene(frame, time);
                    if (secondary != null) {
                        comparePlot.display(secondary.nearby(selected, begin, end),
                                secondary.notes.get(selected - 1), window.alternate);
                        comparePlot.displayScene(frame, time);
                    }
                    schedulePreview(requestedAt);
                });
            } catch (IOException e) {
                runOnUiThread(() -> {
                    if (request != frameRequest || isDestroyed()) return;
                    pausePreview();
                    showFailure("无法读取这一段触点轨迹。", e);
                });
            }
        });
    }

    private Traces readTraces(Study primary, Study secondary, int begin, int end) throws IOException {
        if (traces == null || traces.primary != primary || traces.comparison != secondary
                || traces.begin != begin || traces.end != end) {
            List<StudyTimeline.Stroke> original = primary.timeline.window(begin, end);
            List<StudyTimeline.Stroke> alternate = secondary == null ? Collections.emptyList()
                    : secondary.timeline.window(begin, end);
            traces = new Traces(primary, secondary, begin, end, original, alternate);
        }
        return traces;
    }

    private StudyScene readScene(Context context, boolean mirrored, int time, int selected) {
        if (sceneUnavailable) return null;
        try {
            if (pythonScene == null) {
                pythonScene = MainActivity.python(context).getModule("study_scene").callAttr(
                        "Scene", new File(directory, "source.json").getPath(), mirrored);
                sceneEnd = pythonScene.callAttr("end_ms").toInt();
            }
            return StudyScene.read(pythonScene.callAttr("frame", time, selected).toString());
        } catch (Exception e) {
            if (pythonScene == null) sceneUnavailable = true;
            showFailure("无法显示谱面图层。", e);
            return null;
        }
    }

    private static String summary(Study study, Note note) {
        List<Integer> shared = study.shared.get(note.pointer);
        String text = switch (note.mode) {
            case "chain_start" -> "连划起手";
            case "chain" -> "沿用同一触点";
            case "flick" -> "同一触点额外划动";
            case "reuse" -> "沿用已按下的触点";
            case "dropped" -> "触点不足，规划器未分配此键";
            case "base" -> PlanCache.SMART.equals(study.algorithm) ? "由基础策略分配" : "由" + study.label() + "策略分配";
            default -> "暂无此键的触点分配记录";
        };
        if (note.mode.equals("flick") || note.mode.equals("chain")) {
            int delta = note.anchor - note.time;
            if (delta != 0) text += " · 比谱面晚 " + delta + " ms";
        }
        if (shared != null) text += "\n共用触点 Combo " + comboRanges(shared, note.combo);
        if (!note.reasons.isEmpty()) {
            text += "\n连划尝试遇到 " + String.join("、", note.reasons);
        }
        return text;
    }

    private static String comboRanges(List<Integer> numbers, int combo) {
        List<String> ranges = new ArrayList<>();
        int selectedRange = 0;
        int first = numbers.get(0), last = first;
        for (int index = 1; index <= numbers.size(); index++) {
            if (index < numbers.size() && numbers.get(index) == last + 1) {
                last++;
                continue;
            }
            if (first <= combo && combo <= last) selectedRange = ranges.size();
            ranges.add(first == last ? Integer.toString(first) : first + "–" + last);
            if (index < numbers.size()) first = last = numbers.get(index);
        }
        int begin = Math.max(0, selectedRange - 4), end = Math.min(ranges.size(), selectedRange + 5);
        return (begin > 0 ? "…、" : "") + String.join("、", ranges.subList(begin, end))
                + (end < ranges.size() ? "、…" : "");
    }

    private void chooseComparison() {
        if (current == null || comparing) return;
        if (PlanCache.SMART.equals(current.algorithm)) {
            compareWith(PlanCache.CONSERVATIVE);
            return;
        }
        new AlertDialog.Builder(this)
                .setTitle("选择对照算法")
                .setItems(new String[]{"智能", "保守"}, (dialog, which) ->
                        compareWith(which == 0 ? PlanCache.SMART : PlanCache.CONSERVATIVE))
                .setNegativeButton("取消", null)
                .show();
    }

    private void compareWith(String algorithm) {
        if (comparison != null && comparison.algorithm.equals(algorithm)) return;
        Study primary = current;
        boolean mirrored = primary.mirrored;
        comparing = true;
        compare.setText("正在生成对照…");
        error.setVisibility(View.GONE);
        refreshControls();
        Context context = getApplicationContext();
        MainActivity.PLANNER.execute(() -> {
            try {
                MainActivity.python(context).getModule("android_plan").callAttr(
                        "comparison", directory.getPath(), algorithm, mirrored);
                Study loaded = new Study(new File(directory, algorithm + ".bin"),
                        new File(directory, algorithm + ".json"));
                if (loaded.notes.size() != primary.notes.size() || loaded.mirrored != mirrored) {
                    throw new IOException("对照规划和当前谱面的音符不一致");
                }
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    comparing = false;
                    comparison = loaded;
                    compareLabel.setText("对照 · " + loaded.label());
                    ((View) compareLabel.getParent()).setVisibility(View.VISIBLE);
                    compare.setText(PlanCache.SMART.equals(primary.algorithm) ? "已对照保守" : "更换对照算法");
                    compareSummary.setText(summary(loaded, loaded.notes.get(combo - 1)));
                    refreshControls();
                    renderFrame();
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    if (isDestroyed()) return;
                    comparing = false;
                    compare.setText("重新生成对照");
                    refreshControls();
                });
                showFailure("无法生成算法对照。", e);
            }
        });
    }

    private void showFailure(String message, Exception e) {
        android.util.Log.e("PhigrosAutoplay", message, e);
        runOnUiThread(() -> {
            if (isDestroyed()) return;
            error.setText(message);
            error.setVisibility(View.VISIBLE);
        });
    }

    private static String timeLabel(int time) {
        long absolute = Math.abs((long) time);
        return String.format(Locale.ROOT, "%s%d:%02d.%03d", time < 0 ? "−" : "",
                absolute / 60000, (absolute / 1000) % 60, absolute % 1000);
    }
}
