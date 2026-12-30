package app.phigrosautoplay;

import androidx.activity.ComponentActivity;
import android.app.AlertDialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.provider.Settings;
import android.view.Gravity;
import android.view.View;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.RadioButton;
import android.widget.RadioGroup;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;

public final class SettingsActivity extends ComponentActivity {
    static final String SHOW_CHART_NAME = "showChartName";
    static final String SHOW_TOUCH_MARKERS = "showTouchMarkers";
    static final String START_MANUAL = "startManual";
    private MiuixButton touchTest;

    static SharedPreferences preferences(Context context) {
        return context.getSharedPreferences("app_settings", Context.MODE_PRIVATE);
    }

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        AppUi ui = new AppUi(this);
        LinearLayout page = ui.screen(this, "设置");
        ui.add(page, ui.section("显示与触点"), 20);
        LinearLayout visuals = ui.card();
        ui.add(visuals, settingSwitch(ui, "显示谱面名称", SHOW_CHART_NAME, true), 0);
        ui.divider(visuals);
        ui.add(visuals, settingSwitch(ui, "显示触点", SHOW_TOUCH_MARKERS, false), 0);
        ui.add(visuals, new MarkerPreferencesView(this, ui), 4);
        ui.add(page, visuals, 8);

        ui.add(page, ui.section("播放"), 18);
        LinearLayout controls = ui.card();
        ui.add(controls, ui.text("初始击打者", 15, AppUi.TEXT, true), 4);
        ui.add(controls, initialPlayerPicker(), 4);
        ui.add(page, controls, 8);

        ui.add(page, ui.section("工具"), 18);
        LinearLayout tools = ui.card();
        ui.add(tools, ui.row("管理规划", this::showPlans), 0);
        ui.divider(tools);
        touchTest = ui.row("打开触控自检", this::chooseTouchCount);
        ui.add(tools, touchTest, 0);
        ui.divider(tools);
        ui.add(tools, ui.row("制作名单", this::showCredits), 0);
        ui.add(page, tools, 8);
    }

    private MiuixSwitch settingSwitch(AppUi ui, String label, String key, boolean defaultValue) {
        SharedPreferences store = preferences(this);
        MiuixSwitch option = new MiuixSwitch(this, label, store.getBoolean(key, defaultValue));
        option.setOnCheckedChangeListener((view, checked) -> store.edit().putBoolean(key, checked).apply());
        return option;
    }

    private RadioGroup initialPlayerPicker() {
        RadioGroup group = new RadioGroup(this);
        group.setOrientation(LinearLayout.HORIZONTAL);
        RadioButton program = playerOption("程序");
        RadioButton hand = playerOption("手");
        group.addView(program, new RadioGroup.LayoutParams(0, -2, 1));
        group.addView(hand, new RadioGroup.LayoutParams(0, -2, 1));
        SharedPreferences store = preferences(this);
        group.check(store.getBoolean(START_MANUAL, false) ? hand.getId() : program.getId());
        group.setOnCheckedChangeListener((view, checked) -> store.edit()
                .putBoolean(START_MANUAL, checked == hand.getId()).apply());
        return group;
    }

    private RadioButton playerOption(String label) {
        RadioButton option = new RadioButton(this);
        option.setId(View.generateViewId());
        option.setText(label);
        option.setTextColor(AppUi.TEXT);
        return option;
    }

    private void chooseTouchCount() {
        if (!MainActivity.hasShizuku() || !Settings.canDrawOverlays(this)) {
            Toast.makeText(this, "请先在主界面授权 Shizuku 和悬浮窗。", Toast.LENGTH_LONG).show();
            return;
        }
        String[] counts = new String[10];
        for (int index = 0; index < counts.length; index++) counts[index] = (index + 1) + " 个触点";
        new AlertDialog.Builder(this).setTitle("选择测试触点数")
                .setSingleChoiceItems(counts, 1, null)
                .setNegativeButton("取消", null)
                .setPositiveButton("打开自检", (dialog, which) ->
                        prepareTouchTest(((AlertDialog) dialog).getListView().getCheckedItemPosition() + 1))
                .show();
    }

    private void prepareTouchTest(int count) {
        touchTest.setEnabled(false);
        new Thread(() -> {
            try {
                File file = new File(getCacheDir(), "touch-demo-v2-" + count + ".bin");
                if (!file.isFile()) MainActivity.python(this).getModule("android_plan")
                        .callAttr("demo", file.getPath(), count);
                runOnUiThread(() -> {
                    if (isDestroyed() || isFinishing()) return;
                    touchTest.setEnabled(true);
                    Intent overlay = new Intent(this, OverlayService.class)
                            .putExtra(OverlayService.PLAN_PATH, file.getPath())
                            .putExtra(OverlayService.SELF_TEST, true);
                    startForegroundService(overlay);
                    startActivity(new Intent(this, TouchTestActivity.class).putExtra(TouchTestActivity.COUNT, count));
                });
            } catch (Exception e) {
                android.util.Log.e("PhigrosAutoplay", "Cannot build touch test", e);
                runOnUiThread(() -> {
                    if (isDestroyed() || isFinishing()) return;
                    touchTest.setEnabled(true);
                    Toast.makeText(this, "无法生成触控自检。", Toast.LENGTH_LONG).show();
                });
            }
        }, "phigros-self-test").start();
    }

    private void showCredits() {
        String version;
        try {
            version = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (PackageManager.NameNotFoundException e) {
            version = "未知";
        }
        AppUi ui = new AppUi(this);
        LinearLayout credits = new LinearLayout(this);
        credits.setOrientation(LinearLayout.VERTICAL);
        credits.setGravity(Gravity.CENTER_HORIZONTAL);
        credits.setPadding(ui.dp(24), ui.dp(24), ui.dp(24), ui.dp(10));

        ImageView icon = new ImageView(this);
        icon.setImageResource(R.mipmap.ic_launcher);
        credits.addView(icon, new LinearLayout.LayoutParams(ui.dp(72), ui.dp(72)));

        TextView title = ui.text("Phigros Autoplay - V" + version, 20, AppUi.TEXT, true);
        title.setGravity(Gravity.CENTER);
        ui.add(credits, title, 12);

        TextView authors = ui.text("原作者　昕辰丶\n上游 Phisap　kvarenzn\n项目维护　XYUniverse\nAndroid 版协作　ChatGPT\n界面组件　Miuix (Apache-2.0)",
                15, AppUi.MUTED, false);
        authors.setGravity(Gravity.CENTER);
        authors.setLineSpacing(ui.dp(6), 1);
        ui.add(credits, authors, 14);

        ScrollView scroll = new ScrollView(this);
        scroll.addView(credits);
        new AlertDialog.Builder(this).setView(scroll)
                .setPositiveButton("关闭", null).show();
    }

    private void showPlans() {
        File[] plans = PlanCache.list(this);
        if (plans.length == 0) {
            new AlertDialog.Builder(this).setTitle("管理规划")
                    .setMessage("还没有已缓存的谱面规划。")
                    .setPositiveButton("确定", null).show();
            return;
        }
        String[] labels = new String[plans.length];
        for (int i = 0; i < plans.length; i++) labels[i] = PlanCache.label(this, plans[i]);
        boolean[] selected = new boolean[plans.length];
        AlertDialog dialog = new AlertDialog.Builder(this).setTitle("管理规划")
                .setMultiChoiceItems(labels, selected, (menu, which, checked) -> {
                    selected[which] = checked;
                    ((AlertDialog) menu).getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(hasSelection(selected));
                })
                .setNegativeButton("返回", null)
                .setPositiveButton("删除所选规划", (menu, which) -> deleteSelected(plans, selected))
                .show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(false);
    }

    private static boolean hasSelection(boolean[] selected) {
        for (boolean item : selected) if (item) return true;
        return false;
    }

    private void deleteSelected(File[] plans, boolean[] selected) {
        int deleted = 0, failed = 0;
        for (int i = 0; i < plans.length; i++) {
            if (!selected[i]) continue;
            if (PlanCache.delete(this, plans[i])) {
                OverlayService.disarmIfUsing(this, plans[i]);
                deleted++;
            } else {
                failed++;
            }
        }
        String result = "已删除 " + deleted + " 条规划";
        if (failed > 0) result += "，" + failed + " 条删除失败";
        Toast.makeText(this, result, Toast.LENGTH_SHORT).show();
    }
}
