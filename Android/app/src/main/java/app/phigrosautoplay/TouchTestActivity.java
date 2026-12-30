package app.phigrosautoplay;

import android.app.Activity;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PointF;
import android.os.Build;
import android.os.Bundle;
import android.util.SparseArray;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowInsets;
import android.view.WindowInsetsController;
import android.view.WindowManager;

public final class TouchTestActivity extends Activity {
    static final String COUNT = "touchCount";

    @Override
    protected void onCreate(Bundle state) {
        super.onCreate(state);
        WindowManager.LayoutParams layout = getWindow().getAttributes();
        boolean modernInsets = Build.VERSION.SDK_INT >= Build.VERSION_CODES.R;
        layout.layoutInDisplayCutoutMode = modernInsets
                ? WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS
                : WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        getWindow().setAttributes(layout);
        setContentView(new ContactView(getIntent().getIntExtra(COUNT, 2)));
        if (modernInsets) {
            getWindow().setDecorFitsSystemWindows(false);
            WindowInsetsController bars = getWindow().getInsetsController();
            if (bars != null) {
                bars.setSystemBarsBehavior(WindowInsetsController.BEHAVIOR_SHOW_TRANSIENT_BARS_BY_SWIPE);
                bars.hide(WindowInsets.Type.systemBars());
            }
        } else {
            getWindow().getDecorView().setSystemUiVisibility(
                    View.SYSTEM_UI_FLAG_LAYOUT_STABLE | View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN
                            | View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_FULLSCREEN
                            | View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY);
        }
    }

    private final class ContactView extends View {
        private final SparseArray<PointF> touches = new SparseArray<>();
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float density = getResources().getDisplayMetrics().density;
        private final int expected;
        private int peak;
        private boolean finished;
        private boolean cancelled;

        private ContactView(int count) {
            super(TouchTestActivity.this);
            expected = count;
        }

        @Override
        public boolean onTouchEvent(MotionEvent event) {
            int action = event.getActionMasked();
            if (action == MotionEvent.ACTION_DOWN) {
                peak = 0;
                finished = false;
                cancelled = false;
            }
            if (action == MotionEvent.ACTION_CANCEL) cancelled = true;
            if (action == MotionEvent.ACTION_UP || cancelled) finished = true;
            if (action != MotionEvent.ACTION_CANCEL) peak = Math.max(peak, event.getPointerCount());
            touches.clear();
            if (!finished) {
                for (int index = 0; index < event.getPointerCount(); index++) {
                    if (action == MotionEvent.ACTION_POINTER_UP && index == event.getActionIndex()) continue;
                    touches.put(event.getPointerId(index), new PointF(event.getX(index), event.getY(index)));
                }
            }
            invalidate();
            return true;
        }

        @Override
        protected void onDraw(Canvas canvas) {
            canvas.drawColor(AppUi.BACKGROUND);
            paint.setColor(AppUi.TEXT);
            paint.setTextSize(23 * density);
            canvas.drawText("触控自检", 28 * density, 43 * density, paint);
            paint.setTextSize(15 * density);
            canvas.drawText("点悬浮窗「开始」。触点将依次按下、同时保持，再全部抬起。", 28 * density, 75 * density, paint);
            paint.setColor(AppUi.SOFT_ACCENT);
            canvas.drawText("目标 " + expected + " 个触点    实测峰值 " + peak + " 个触点", 28 * density, 106 * density, paint);
            if (finished) {
                String result = cancelled ? "测试已中断" : peak >= expected ? "通过" : "触点数未达到目标";
                canvas.drawText(result, 28 * density, 138 * density, paint);
            }
            for (int i = 0; i < touches.size(); i++) {
                PointF point = touches.valueAt(i);
                paint.setColor(touches.keyAt(i) == 0 ? 0xFF83DDD1 : 0xFFFCCD88);
                canvas.drawCircle(point.x, point.y, 23 * density, paint);
            }
        }
    }
}
