package app.phigrosautoplay;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.view.View;
import android.widget.LinearLayout;
import android.widget.SeekBar;
import android.widget.TextView;

final class MarkerPreferencesView extends LinearLayout {
    private final SharedPreferences store;
    private final TextView opacityLabel, radiusLabel;
    private final SeekBar opacity, radius;
    private final Preview preview;
    private final SharedPreferences.OnSharedPreferenceChangeListener showChanged = (preferences, key) -> {
        if (SettingsActivity.SHOW_TOUCH_MARKERS.equals(key)) updateAvailability();
    };

    MarkerPreferencesView(Context context, AppUi ui) {
        super(context);
        setOrientation(VERTICAL);
        store = SettingsActivity.preferences(context);
        MarkerStyle current = MarkerStyle.read(store);
        opacityLabel = ui.text("", 14, AppUi.TEXT, true);
        radiusLabel = ui.text("", 14, AppUi.TEXT, true);
        opacity = slider(ui, 0, 100, current.opacity(), MarkerStyle.OPACITY);
        radius = slider(ui, MarkerStyle.MIN_RADIUS, MarkerStyle.MAX_RADIUS, current.radius(), MarkerStyle.RADIUS);
        ui.add(this, opacityLabel, 0);
        ui.add(this, opacity, 1);
        ui.add(this, radiusLabel, 4);
        ui.add(this, radius, 1);
        ui.add(this, ui.text("预览", 14, AppUi.MUTED, false), 7);
        preview = new Preview(context, ui);
        int previewHeight = Math.max(ui.dp(54), 2 * MarkerStyle.MAX_RADIUS + ui.dp(16));
        addView(preview, new LinearLayout.LayoutParams(-1, previewHeight));
        int cap = Math.round(MarkerStyle.maximumOverlayAlpha(context) * 100);
        if (cap < 100) {
            ui.add(this, ui.text("悬浮触点最高显示 " + cap + "%，确保触摸能穿过悬浮窗。",
                    12, AppUi.MUTED, false), 5);
        }
        ui.add(this, ui.button("恢复默认值", this::reset), 8);
        refresh();
        updateAvailability();
    }

    @Override protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        store.registerOnSharedPreferenceChangeListener(showChanged);
        updateAvailability();
    }

    @Override protected void onDetachedFromWindow() {
        store.unregisterOnSharedPreferenceChangeListener(showChanged);
        super.onDetachedFromWindow();
    }

    private void updateAvailability() {
        boolean enabled = store.getBoolean(SettingsActivity.SHOW_TOUCH_MARKERS, false);
        setEnabled(enabled);
        setAlpha(enabled ? 1f : .64f);
        for (int i = 0; i < getChildCount(); i++) getChildAt(i).setEnabled(enabled);
    }

    private SeekBar slider(AppUi ui, int min, int max, int initial, String key) {
        SeekBar seek = new SeekBar(getContext());
        seek.setMin(min);
        seek.setMax(max);
        seek.setProgress(initial);
        seek.setMinimumHeight(ui.dp(40));
        seek.setProgressTintList(AppUi.SLIDER_TINT);
        seek.setThumbTintList(AppUi.SLIDER_TINT);
        seek.setOnSeekBarChangeListener(new SeekBar.OnSeekBarChangeListener() {
            @Override public void onStartTrackingTouch(SeekBar bar) { }
            @Override public void onStopTrackingTouch(SeekBar bar) { }
            @Override public void onProgressChanged(SeekBar bar, int progress, boolean fromUser) {
                if (fromUser && bar.isEnabled()) store.edit().putInt(key, progress).apply();
                if (preview != null) refresh();
            }
        });
        return seek;
    }

    private void reset() {
        if (!isEnabled()) return;
        MarkerStyle defaults = MarkerStyle.defaults();
        store.edit().remove(MarkerStyle.OPACITY).remove(MarkerStyle.RADIUS).apply();
        opacity.setProgress(defaults.opacity());
        radius.setProgress(defaults.radius());
        refresh();
    }

    private void refresh() {
        String alpha = "触点透明度 " + opacity.getProgress() + "%";
        String size = "触点大小 " + radius.getProgress() + " px";
        opacityLabel.setText(alpha);
        opacity.setContentDescription(alpha);
        radiusLabel.setText(size);
        radius.setContentDescription(size);
        preview.style = new MarkerStyle(opacity.getProgress(), radius.getProgress());
        preview.invalidate();
    }

    private static final class Preview extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private MarkerStyle style;

        Preview(Context context, AppUi ui) {
            super(context);
            setBackground(AppUi.shape(0xFF102027, AppUi.LINE, ui.dp(10), ui.dp(1)));
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        }

        @Override protected void onDraw(Canvas canvas) {
            float x = getWidth() / 2f, y = getHeight() / 2f;
            paint.setColor(AppUi.LINE);
            canvas.drawLine(getWidth() / 8f, y, 7 * getWidth() / 8f, y, paint);
            if (style == null || style.opacity() == 0) return;
            int radius = style.radius();
            int layer = canvas.saveLayerAlpha(x - radius - 1, y - radius - 1,
                    x + radius + 1, y + radius + 1, Math.round(style.opacity() * 2.55f));
            MarkerStyle.draw(canvas, paint, x, y, radius);
            canvas.restoreToCount(layer);
        }
    }
}
