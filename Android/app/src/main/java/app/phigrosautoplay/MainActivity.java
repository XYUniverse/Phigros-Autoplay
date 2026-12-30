package app.phigrosautoplay;

import android.Manifest;
import androidx.activity.ComponentActivity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.database.Cursor;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.Spinner;
import android.widget.ArrayAdapter;
import android.widget.TextView;

import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.util.Locale;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import rikka.shizuku.Shizuku;

public final class MainActivity extends ComponentActivity {
    private static final int OPEN_CHART = 1;
    private static final int SHIZUKU_PERMISSION = 2;
    private static final int OPEN_ONLINE_CHART = 4;
    private static final String LAST_PLAN = "lastPlan";
    private static final String CHOOSE_CHART = "选择在线或本地谱面，或打开已规划谱面。";
    static final ExecutorService PLANNER = Executors.newSingleThreadExecutor();
    private AppUi ui;
    private TextView message, selectedChart;
    private MiuixButton shizukuPermission, overlayPermission, selectOnline, select, savedPlans, planChart, study, launch, settings;
    private LinearLayout planOptions;
    private MiuixSwitch mirror;
    private Spinner algorithm;
    private File chartFile;
    private boolean chartTemporary;
    private String chartHash, chartName;
    private File planFile;
    private boolean busy;
    private final Shizuku.OnBinderReceivedListener binderListener = () -> runOnUiThread(this::refresh);
    private final Shizuku.OnBinderDeadListener deadListener = () -> runOnUiThread(this::refresh);
    private final Shizuku.OnRequestPermissionResultListener permissionListener =
            (request, result) -> runOnUiThread(this::refresh);

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        ui = new AppUi(this);
        LinearLayout page = ui.screen(this, "Phigros Autoplay");
        LinearLayout permissions = ui.card();
        
        LinearLayout permissionRow = new LinearLayout(this);
        shizukuPermission = ui.button("授权 Shizuku", this::authorizeShizuku);
        overlayPermission = ui.button("开启悬浮窗权限", () -> startActivity(new Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION, Uri.parse("package:" + getPackageName()))));
        ui.addEqual(permissionRow, shizukuPermission, 0);
        ui.addEqual(permissionRow, overlayPermission, 8);
        ui.add(permissions, permissionRow, 0);
        ui.add(page, ui.section("权限"), 20);
        ui.add(page, permissions, 8);

        LinearLayout planner = ui.card();
        selectOnline = ui.row("在线选择谱面",
                () -> startActivityForResult(new Intent(this, OnlineChartActivity.class), OPEN_ONLINE_CHART));
        select = ui.row("选择本地谱面", this::openChart);
        savedPlans = ui.row("打开已规划谱面", this::openSavedPlan);
        ui.add(planner, selectOnline, 0);
        ui.divider(planner);
        ui.add(planner, select, 0);
        ui.divider(planner);
        ui.add(planner, savedPlans, 0);
        selectedChart = ui.text("", 14, AppUi.SOFT_ACCENT, false);
        selectedChart.setPadding(ui.dp(2), 0, ui.dp(2), 0);
        selectedChart.setVisibility(View.GONE);
        ui.add(planner, selectedChart, 8);

        planOptions = new LinearLayout(this);
        planOptions.setOrientation(LinearLayout.VERTICAL);
        TextView algorithmTitle = ui.text("规划算法", 16, AppUi.TEXT, true);
        ui.add(planOptions, algorithmTitle, 0);
        algorithm = createAlgorithmPicker();
        algorithmTitle.setLabelFor(algorithm.getId());
        FrameLayout selection = new FrameLayout(this);
        selection.setBackground(AppUi.shape(AppUi.INPUT, AppUi.LINE, ui.dp(16), 0));
        selection.addView(algorithm, new FrameLayout.LayoutParams(-1, -2));
        ui.add(planOptions, selection, 10);
        mirror = new MiuixSwitch(this, "镜像模式", false);
        mirror.setOnCheckedChangeListener((button, checked) -> invalidatePlan());
        ui.add(planOptions, mirror, 4);
        planChart = ui.button("规划谱面", this::planSelectedChart);
        ui.buttonStyle(planChart, AppUi.ACCENT, 0xFFFFFFFF);
        ui.add(planOptions, planChart, 6);
        ui.add(planner, planOptions, 12);
        study = ui.row("查看规划诊断", this::openStudy);
        ui.add(planner, study, 8);
        ui.add(page, ui.section("谱面规划"), 18);
        ui.add(page, planner, 8);
        algorithm.setOnItemSelectedListener(new android.widget.AdapterView.OnItemSelectedListener() {
            @Override public void onItemSelected(android.widget.AdapterView<?> parent, View view, int position, long id) {
                invalidatePlan();
            }
            @Override public void onNothingSelected(android.widget.AdapterView<?> parent) { }
        });
        LinearLayout playback = new LinearLayout(this);
        launch = ui.button("开始", () -> launchOverlay(planFile));
        ui.buttonStyle(launch, AppUi.ACCENT, 0xFFFFFFFF);
        ui.addEqual(playback, launch, 0);
        ui.addEqual(playback, ui.button("关闭悬浮窗", () -> stopService(new Intent(this, OverlayService.class))), 8);
        ui.add(page, playback, 16);
        message = ui.text(CHOOSE_CHART,
                14, AppUi.MUTED, false);
        message.setLineSpacing(ui.dp(3), 1);
        message.setPadding(ui.dp(2), 0, ui.dp(2), 0);
        ui.add(page, message, 13);
        settings = ui.row("设置", () -> startActivity(new Intent(this, SettingsActivity.class)));
        LinearLayout settingsCard = ui.card();
        ui.add(settingsCard, settings, 0);
        ui.add(page, settingsCard, 16);
        PlanCache.migrate(this);
        String remembered = getPreferences(MODE_PRIVATE).getString(LAST_PLAN, null);
        String preferred = PlanCache.preferredName(remembered);
        File previous = PlanCache.find(this, preferred);
        if (previous != null) {
            showSavedPlan(previous);
        } else if (remembered != null && !remembered.equals(preferred)) {
            message.setText("上次使用的是 V1.3.5 智能规划。重新选谱并规划即可使用新版轨迹。");
        }
        Shizuku.addBinderReceivedListener(binderListener);
        Shizuku.addBinderDeadListener(deadListener);
        Shizuku.addRequestPermissionResultListener(permissionListener);
        refresh();
        requestNotificationPermission();
    }

    private Spinner createAlgorithmPicker() {
        Spinner spinner = new Spinner(this, Spinner.MODE_DROPDOWN);
        spinner.setId(View.generateViewId());
        spinner.setMinimumHeight(ui.dp(48));
        spinner.setPopupBackgroundDrawable(AppUi.shape(AppUi.SURFACE, AppUi.LINE, ui.dp(16), 0));
        String[] labels = {PlanCache.algorithmLabel(PlanCache.SMART), PlanCache.algorithmLabel(PlanCache.AGGRESSIVE)};
        ArrayAdapter<String> choices = new ArrayAdapter<>(this, android.R.layout.simple_spinner_item, labels) {
            @Override public View getView(int position, View convert, ViewGroup parent) {
                TextView row = (TextView) super.getView(position, convert, parent);
                row.setTextColor(AppUi.TEXT);
                row.setTextSize(15);
                row.setPadding(ui.dp(13), 0, ui.dp(8), 0);
                return row;
            }
        };
        choices.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item);
        spinner.setAdapter(choices);
        return spinner;
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (planFile != null && !planFile.isFile()) {
            String remembered = getPreferences(MODE_PRIVATE).getString(LAST_PLAN, null);
            if (planFile.getName().equals(remembered)) {
                getPreferences(MODE_PRIVATE).edit().remove(LAST_PLAN).apply();
            }
            planFile = null;
            if (chartFile == null) selectedChart.setVisibility(View.GONE);
            message.setText(chartFile == null ? "当前规划已删除。" + CHOOSE_CHART
                    : "当前规划已删除。点「规划谱面」可重新生成。");
        }
        refresh();
    }

    static boolean hasShizuku() {
        try {
            return Shizuku.pingBinder() && Shizuku.checkSelfPermission() == PackageManager.PERMISSION_GRANTED;
        } catch (RuntimeException e) {
            return false;
        }
    }

    private void refresh() {
        if (settings == null) return;
        boolean shizuku = hasShizuku();
        boolean overlay = Settings.canDrawOverlays(this);
        updatePermission(shizukuPermission, shizuku, "授权 Shizuku", "Shizuku 已授权");
        updatePermission(overlayPermission, overlay, "开启悬浮窗权限", "悬浮窗已授权");
        selectOnline.setEnabled(!busy);
        select.setEnabled(!busy);
        savedPlans.setEnabled(!busy);
        planOptions.setVisibility(planFile != null && chartFile == null ? View.GONE : View.VISIBLE);
        algorithm.setEnabled(!busy);
        mirror.setEnabled(!busy);
        planChart.setEnabled(!busy && chartFile != null);
        study.setVisibility(planFile != null && !busy ? View.VISIBLE : View.GONE);
        settings.setEnabled(!busy);
        launch.setEnabled(!busy && planFile != null && shizuku && overlay);
    }

    private void updatePermission(MiuixButton button, boolean authorized, String action, String complete) {
        button.setText(authorized ? complete : action);
        ui.buttonStyle(button, authorized ? AppUi.SELECTED : AppUi.CONTROL, authorized ? AppUi.SOFT_ACCENT : AppUi.TEXT);
    }

    private void requestNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
                && !getPreferences(MODE_PRIVATE).getBoolean("notificationEntryAsked", false)) {
            getPreferences(MODE_PRIVATE).edit().putBoolean("notificationEntryAsked", true).apply();
            requestPermissions(new String[]{Manifest.permission.POST_NOTIFICATIONS}, 3);
        }
    }

    private void authorizeShizuku() {
        try {
            if (!Shizuku.pingBinder()) {
                message.setText(Build.VERSION.SDK_INT >= Build.VERSION_CODES.R
                        ? "请先打开 Shizuku，并用无线调试启动服务。"
                        : "Android 10 请用电脑 USB ADB 启动 Shizuku。已 Root 的设备可直接在 Shizuku 内启动。");
            } else if (!hasShizuku()) {
                if (Shizuku.shouldShowRequestPermissionRationale()) {
                    message.setText("请到 Shizuku 的应用授权页允许 Phigros Autoplay。");
                } else {
                    Shizuku.requestPermission(SHIZUKU_PERMISSION);
                }
            }
        } catch (RuntimeException e) {
            message.setText("Shizuku 暂无法连接，请检查它的运行状态。");
        }
    }

    private void openChart() {
        Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        picker.setType("*/*");
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(picker, OPEN_CHART);
    }

    private void openSavedPlan() {
        if (busy) return;
        File[] plans = PlanCache.list(this);
        if (plans.length == 0) {
            message.setText("还没有已保存的规划。选择在线或本地谱面后点「规划谱面」。");
            return;
        }
        String[] labels = new String[plans.length];
        for (int i = 0; i < plans.length; i++) labels[i] = PlanCache.label(this, plans[i]);
        new AlertDialog.Builder(this).setTitle("打开已规划谱面")
                .setItems(labels, (dialog, index) -> {
                    String name = plans[index].getName();
                    File plan = PlanCache.find(this, PlanCache.preferredName(name));
                    if (plan == null) plan = PlanCache.find(this, name);
                    if (plan == null) {
                        message.setText("这份规划已被删除，请重新选择。");
                        return;
                    }
                    stopService(new Intent(this, OverlayService.class));
                    clearImportedChart();
                    showSavedPlan(plan);
                })
                .setNegativeButton("取消", null)
                .show();
    }

    private void showSavedPlan(File plan) {
        selectedChart.setText("已打开 " + PlanCache.label(this, plan));
        selectedChart.setVisibility(View.VISIBLE);
        finishWork(plan, "已保存的规划已就绪。点「开始」打开悬浮窗。");
    }

    private void clearImportedChart() {
        File source = chartFile;
        if (chartTemporary && source != null) PLANNER.execute(source::delete);
        chartFile = null;
        chartTemporary = false;
        chartHash = null;
        chartName = null;
    }

    private String currentAlgorithm() {
        return algorithm.getSelectedItemPosition() == 1 ? PlanCache.AGGRESSIVE : PlanCache.SMART;
    }

    @Override
    protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null) return;
        if (request == OPEN_ONLINE_CHART) {
            String path = data.getStringExtra(OnlineChartActivity.CHART_PATH);
            if (path != null) importChart(null, new File(path), data.getStringExtra(OnlineChartActivity.CHART_NAME));
        } else if (request == OPEN_CHART && data.getData() != null) {
            importChart(data.getData(), null, null);
        }
    }

    private void importChart(Uri uri, File downloaded, String onlineName) {
        boolean temporary = uri != null;
        File previousPlan = planFile;
        beginWork("正在读取谱面…");
        PLANNER.execute(() -> {
            File file = downloaded;
            try {
                String name = temporary ? displayName(uri) : onlineName;
                if (temporary) {
                    file = File.createTempFile("chart-", ".chart", getCacheDir());
                    try (InputStream input = getContentResolver().openInputStream(uri)) {
                        if (input == null) throw new IOException("无法打开文件");
                        Files.copy(input, file.toPath(), StandardCopyOption.REPLACE_EXISTING);
                    }
                }
                String hash = chartHash(file);
                File imported = file;
                runOnUiThread(() -> {
                    if (isDestroyed()) {
                        if (temporary) imported.delete();
                        return;
                    }
                    clearImportedChart();
                    chartFile = imported;
                    chartTemporary = temporary;
                    chartHash = hash;
                    chartName = name;
                    showSelectedChart(name);
                    finishWork(null, "谱面已选择。确认镜像模式后，点「规划谱面」。");
                });
            } catch (Exception e) {
                if (temporary && file != null) file.delete();
                android.util.Log.e("PhigrosAutoplay", "Chart import failed", e);
                runOnUiThread(() -> finishWork(previousPlan, "无法读取谱面文件。请重新选择。"));
            }
        });
    }

    private static String chartHash(File file) throws IOException, java.security.NoSuchAlgorithmException {
        MessageDigest digest = MessageDigest.getInstance("SHA-256");
        try (InputStream input = Files.newInputStream(file.toPath())) {
            byte[] buffer = new byte[65536];
            int count;
            while ((count = input.read(buffer)) != -1) digest.update(buffer, 0, count);
        }
        StringBuilder hash = new StringBuilder();
        for (byte value : digest.digest()) hash.append(String.format(Locale.ROOT, "%02x", value & 255));
        return hash.toString();
    }

    private void showSelectedChart(String name) {
        selectedChart.setText(name == null ? "已选择谱面文件" : "已选择 " + name);
        selectedChart.setVisibility(View.VISIBLE);
    }

    private String displayName(Uri uri) {
        try (Cursor row = getContentResolver().query(uri,
                new String[]{OpenableColumns.DISPLAY_NAME}, null, null, null)) {
            if (row != null && row.moveToFirst()) {
                String value = row.getString(0);
                if (value != null && !value.trim().isEmpty()) return value;
            }
        } catch (RuntimeException ignored) { }
        String segment = uri.getLastPathSegment();
        if (segment == null) return null;
        String candidate = segment.substring(Math.max(segment.lastIndexOf('/'), segment.lastIndexOf(':')) + 1);
        String lower = candidate.toLowerCase(Locale.ROOT);
        return lower.endsWith(".json") || lower.endsWith(".pez") || lower.endsWith(".pec") ? candidate : null;
    }

    private void invalidatePlan() {
        if (busy || chartFile == null || planFile == null) return;
        stopService(new Intent(this, OverlayService.class));
        finishWork(null, "规划选项已更改。点「规划谱面」应用。");
    }

    private void planSelectedChart() {
        if (busy || chartFile == null) return;
        beginWork("正在规划谱面…");
        File source = chartFile;
        String hash = chartHash, chosen = currentAlgorithm(), name = chartName;
        boolean mirrored = mirror.isChecked();
        PLANNER.execute(() -> {
            try {
                File planned = prepare(source, hash, chosen, name, mirrored);
                String ready = mirrored ? "镜像谱面已就绪。" : "谱面已就绪。";
                runOnUiThread(() -> finishWork(planned, ready + "点「开始」打开悬浮窗，再切到 Phigros。"));
            } catch (Exception e) {
                android.util.Log.e("PhigrosAutoplay", "Chart planning failed", e);
                runOnUiThread(() -> finishWork(null, "无法规划。请检查所选谱面文件。\n" + e.getMessage()));
            }
        });
    }

    private File prepare(File source, String hash, String chosen, String name, boolean mirrored) throws IOException {
        File target = PlanCache.file(this, chosen, hash, mirrored);
        if (!target.isFile() || !PlanCache.hasStudy(this, target)) {
            File directory = PlanCache.studyDirectory(this, target);
            python(this).getModule("android_plan").callAttr("prepare", source.getPath(), target.getPath(),
                    chosen, mirrored, directory.getPath());
        }
        PlanCache.rememberName(this, target, name);
        return target;
    }

    private void openStudy() {
        File plan = planFile;
        if (plan == null || busy) return;
        if (!PlanCache.hasStudy(this, plan)) {
            message.setText("这份规划尚无诊断数据。重新选择原谱面，点「规划谱面」即可生成。");
            return;
        }
        startActivity(new Intent(this, StudyActivity.class).putExtra(StudyActivity.PLAN, plan.getName()));
    }

    static synchronized Python python(Context context) {
        if (!Python.isStarted()) Python.start(new AndroidPlatform(context.getApplicationContext()));
        return Python.getInstance();
    }

    private void beginWork(String text) {
        stopService(new Intent(this, OverlayService.class));
        busy = true;
        planFile = null;
        message.setText(text);
        refresh();
    }

    private void finishWork(File planned, String text) {
        if (isDestroyed()) return;
        busy = false;
        planFile = planned;
        if (planned != null) getPreferences(MODE_PRIVATE).edit().putString(LAST_PLAN, planned.getName()).apply();
        message.setText(text);
        refresh();
    }

    private void launchOverlay(File plan) {
        if (plan == null || !plan.isFile() || !hasShizuku() || !Settings.canDrawOverlays(this)) return;
        String title = chartName == null ? PlanCache.name(this, plan) : chartName;
        Intent overlay = new Intent(this, OverlayService.class)
                .putExtra(OverlayService.PLAN_PATH, plan.getPath())
                .putExtra(OverlayService.PLAN_NAME, title);
        startForegroundService(overlay);
        message.setText("悬浮按钮已开启。切到 Phigros，在首音符到判定线时点「开始」。可拖动悬浮窗避开谱面。");
    }

    @Override
    protected void onDestroy() {
        clearImportedChart();
        Shizuku.removeBinderReceivedListener(binderListener);
        Shizuku.removeBinderDeadListener(deadListener);
        Shizuku.removeRequestPermissionResultListener(permissionListener);
        super.onDestroy();
    }
}
