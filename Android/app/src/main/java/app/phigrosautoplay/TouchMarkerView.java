package app.phigrosautoplay;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.os.RemoteException;
import android.view.View;

import java.util.Arrays;

final class TouchMarkerView extends View {
    private static final float[] NO_POINTS = new float[0];
    private final ITouchPlayer player;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int[] origin = new int[2];
    private final Runnable refresh = this::refresh;
    private int radius;
    private float[] points = NO_POINTS;

    TouchMarkerView(Context context, ITouchPlayer player, int radius) {
        super(context);
        this.player = player;
        this.radius = radius;
        setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
    }

    void setRadius(int radius) {
        if (this.radius == radius) return;
        this.radius = radius;
        invalidate();
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        postOnAnimation(refresh);
    }

    @Override
    protected void onDetachedFromWindow() {
        removeCallbacks(refresh);
        super.onDetachedFromWindow();
    }

    private void refresh() {
        if (!isAttachedToWindow()) return;
        float[] latest;
        try {
            latest = player.getTouchMarkers();
        } catch (RemoteException e) {
            points = NO_POINTS;
            invalidate();
            return;
        }
        if (!Arrays.equals(latest, points)) {
            points = latest;
            invalidate();
        }
        postOnAnimation(refresh);
    }

    @Override
    protected void onDraw(Canvas canvas) {
        if (points.length == 0) return;
        getLocationOnScreen(origin);
        for (int i = 0; i < points.length; i += 2) {
            float x = points[i] - origin[0];
            float y = points[i + 1] - origin[1];
            MarkerStyle.draw(canvas, paint, x, y, radius);
        }
    }
}
