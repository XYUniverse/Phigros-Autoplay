package app.phigrosautoplay;

import android.app.Activity;
import android.content.Context;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.graphics.Insets;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.os.Build;
import android.view.Gravity;
import android.view.View;
import android.view.WindowInsets;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

final class AppUi {
    static final int TEXT = 0xFFF2F8F6;
    static final int MUTED = 0xFFABC0C2;
    static final int ACCENT = 0xFFADEBCF;
    static final int LINE = 0xFF34505A;
    static final int SURFACE = 0xFF17262D;
    static final int DISABLED = 0xFF758487;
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
        scroll.setBackground(new GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
                new int[]{0xFF172830, 0xFF101A20}));
        FrameLayout viewport = new FrameLayout(context);
        LinearLayout page = new ContentColumn(wideLandscape);
        page.setOrientation(LinearLayout.VERTICAL);
        viewport.addView(page, new FrameLayout.LayoutParams(-1, -2, Gravity.TOP | Gravity.CENTER_HORIZONTAL));
        scroll.addView(viewport, new ScrollView.LayoutParams(-1, -2));
        padForInsets(scroll, wideLandscape ? 12 : 20, wideLandscape ? 16 : 24, false);
        add(page, text(heading, 31, TEXT, true), 0);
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
        card.setPadding(dp(15), dp(13), dp(15), dp(15));
        card.setBackground(shape(SURFACE, LINE, dp(18), dp(1)));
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

    Button button(String label, Runnable action) {
        Button button = new Button(context);
        button.setText(label);
        button.setTextSize(14);
        button.setAllCaps(false);
        button.setMinWidth(0);
        button.setMinimumWidth(0);
        button.setMinHeight(dp(49));
        button.setMinimumHeight(dp(49));
        button.setPadding(dp(12), dp(9), dp(12), dp(9));
        button.setStateListAnimator(null);
        button.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        button.setOnClickListener(view -> action.run());
        buttonStyle(button, 0xFF22353D, TEXT);
        return button;
    }

    void buttonStyle(Button button, int fill, int text) {
        GradientDrawable background = shape(fill, LINE, dp(12), dp(1));
        background.setColor(new ColorStateList(ENABLED_STATES, new int[]{0xFF202F35, fill}));
        button.setTextColor(new ColorStateList(ENABLED_STATES, new int[]{0xFF93A8A9, text}));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33FFFFFF), background, null));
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
