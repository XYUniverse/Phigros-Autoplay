package app.phigrosautoplay;

import android.app.Activity;
import android.content.Context;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.graphics.drawable.ClipDrawable;
import android.graphics.drawable.LayerDrawable;
import android.widget.SeekBar;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

final class AppUi {
    static final int BACKGROUND = 0xFF111113;
    static final int TEXT = 0xFFF5F5F7;
    static final int MUTED = 0xFFA4A4AE;
    static final int ACCENT = 0xFF3985FF;
    static final int LINE = 0xFF36363E;
    static final int SURFACE = 0xFF1E1E23;
    static final int DISABLED = 0xFF696972;
    static final int CONTROL = 0xFF303038;
    static final int INPUT = 0xFF28282F;
    static final int SELECTED = 0xFF253A5A;
    static final int SOFT_ACCENT = 0xFFA9CAFF;
    private static final int[][] ENABLED_STATES = {{-android.R.attr.state_enabled}, {}};
    static final ColorStateList SLIDER_TINT = new ColorStateList(ENABLED_STATES, new int[]{DISABLED, ACCENT});
    private final Context context;

    AppUi(Context context) {
        this.context = context;
    }

    LinearLayout screen(Activity activity, String heading) {
        return screen(activity, heading, false);
    }

    LinearLayout screen(Activity activity, String heading, boolean wideLandscape) {
        ScrollView scroll = new ScrollView(context);
        scroll.setFillViewport(true);
        scroll.setClipToPadding(wideLandscape);
        scroll.setBackgroundColor(BACKGROUND);
        scroll.setVerticalScrollBarEnabled(false);
        scroll.setOverScrollMode(View.OVER_SCROLL_IF_CONTENT_SCROLLS);
        FrameLayout viewport = new FrameLayout(context);
        LinearLayout page = new ContentColumn(wideLandscape);
        page.setOrientation(LinearLayout.VERTICAL);
        viewport.addView(page, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP | Gravity.CENTER_HORIZONTAL));
        scroll.addView(viewport, new ScrollView.LayoutParams(-1, -2));
        padForInsets(scroll, wideLandscape ? 12 : 16, wideLandscape ? 12 : 20, false);
        if (!(activity instanceof MainActivity)) {
            MiuixButton back = button("‹  返回", activity::finish);
            back.setColors(BACKGROUND, SOFT_ACCENT);
            page.addView(back, new LinearLayout.LayoutParams(dp(82), -2));
        }
        add(page, text(heading, 32, TEXT, true), 6);
        activity.setContentView(scroll);
        return page;
    }

    void padForInsets(View view, int sideDp, int verticalDp, boolean includeKeyboard) {
        int side = dp(sideDp);
        int vertical = dp(verticalDp);
        view.setPadding(side, vertical, side, vertical);
        // Android 10 的窗口装饰会避开系统栏，选谱页通过 adjustResize 避开键盘。
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            view.setOnApplyWindowInsetsListener((target, insets) -> {
                int types = WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout();
                if (includeKeyboard) types |= WindowInsets.Type.ime();
                Insets safe = insets.getInsets(types);
                target.setPadding(side + safe.left, vertical + safe.top,
                        side + safe.right, vertical + safe.bottom);
                return insets;
            });
        }
    }

    LinearLayout card() {
        LinearLayout card = new LinearLayout(context);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(14), dp(10), dp(14), dp(10));
        card.setBackground(shape(SURFACE, LINE, dp(22), 0));
        return card;
    }

    TextView text(String label, int size, int color, boolean emphasized) {
        TextView text = new TextView(context);
        text.setText(label);
        text.setTextSize(size);
        text.setTextColor(color);
        text.setTypeface(Typeface.create(emphasized ? "sans-serif-medium" : "sans-serif", Typeface.NORMAL));
        return text;
    }

    MiuixButton button(String label, Runnable action) {
        return new MiuixButton(context, label, action);
    }

    MiuixButton row(String label, Runnable action) {
        MiuixButton button = button(label, action);
        button.navigationRow();
        return button;
    }

    void buttonStyle(MiuixButton button, int fill, int text) {
        button.setColors(fill, text);
    }

    TextView section(String label) {
        TextView view = text(label, 13, MUTED, true);
        view.setPadding(dp(5), 0, dp(5), 0);
        return view;
    }

    void divider(LinearLayout parent) {
        View line = new View(context);
        line.setBackgroundColor(LINE);
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(-1, dp(1));
        lp.leftMargin = dp(4);
        lp.rightMargin = dp(4);
        parent.addView(line, lp);
    }

    // Native precision scrubber intentionally retained for onStart/onStop tracking and accessibility.
    void styleSeekBar(SeekBar seek) {
        seek.setProgressTintList(SLIDER_TINT);
        seek.setThumbTintList(ColorStateList.valueOf(0xFFF5F5F7));
        GradientDrawable track = shape(0xFF36363E, LINE, dp(10), 0);
        track.setSize(dp(100), dp(12));
        GradientDrawable fill = shape(ACCENT, LINE, dp(10), 0);
        fill.setSize(dp(100), dp(12));
        ClipDrawable progress = new ClipDrawable(fill, Gravity.LEFT, ClipDrawable.HORIZONTAL);
        LayerDrawable layers = new LayerDrawable(new android.graphics.drawable.Drawable[]{track, progress});
        layers.setId(0, android.R.id.background);
        layers.setId(1, android.R.id.progress);
        layers.setLayerHeight(0, dp(12));
        layers.setLayerHeight(1, dp(12));
        layers.setLayerGravity(0, Gravity.FILL_HORIZONTAL | Gravity.CENTER_VERTICAL);
        layers.setLayerGravity(1, Gravity.FILL_HORIZONTAL | Gravity.CENTER_VERTICAL);
        seek.setProgressDrawable(layers);
        GradientDrawable thumb = shape(0xFFF5F5F7, LINE, dp(12), 0);
        thumb.setSize(dp(16), dp(16));
        seek.setThumb(thumb);
        seek.setThumbTintList(new ColorStateList(ENABLED_STATES, new int[]{DISABLED, 0xFFF5F5F7}));
        seek.setProgressTintList(SLIDER_TINT);
        seek.setMinimumHeight(dp(42));
    }

    void add(LinearLayout parent, View child, int topSpace) {
        LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(-1, -2);
        layout.topMargin = dp(topSpace);
        parent.addView(child, layout);
    }

    void addEqual(LinearLayout parent, View child, int leftSpace) {
        LinearLayout.LayoutParams layout = new LinearLayout.LayoutParams(0, -2, 1);
        layout.leftMargin = dp(leftSpace);
        parent.addView(child, layout);
    }

    int dp(int value) {
        return Math.round(value * context.getResources().getDisplayMetrics().density);
    }

    static GradientDrawable shape(int fill, int stroke, int radius, int width) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(fill);
        shape.setCornerRadius(radius);
        if (width > 0) shape.setStroke(width, stroke);
        return shape;
    }

    private final class ContentColumn extends LinearLayout {
        private final boolean wideLandscape;

        ContentColumn(boolean wideLandscape) {
            super(context);
            this.wideLandscape = wideLandscape;
        }

        @Override
        protected void onMeasure(int widthSpec, int heightSpec) {
            boolean landscape = getResources().getConfiguration().orientation == Configuration.ORIENTATION_LANDSCAPE;
            int width = Math.min(MeasureSpec.getSize(widthSpec), dp(wideLandscape && landscape ? 1040 : 560));
            super.onMeasure(MeasureSpec.makeMeasureSpec(width, MeasureSpec.EXACTLY), heightSpec);
        }
    }
}
