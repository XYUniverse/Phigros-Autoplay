package app.phigrosautoplay;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.hardware.input.InputManager;
import android.os.Build;

record MarkerStyle(int opacity, int radius) {
    static final String OPACITY = "touchMarkerOpacity";
    static final String RADIUS = "touchMarkerRadius";
    static final int DEFAULT_OPACITY = 55;
    static final int DEFAULT_RADIUS = 30;
    static final int MIN_RADIUS = 5;
    static final int MAX_RADIUS = 50;

    MarkerStyle {
        opacity = Math.max(0, Math.min(100, opacity));
        radius = Math.max(MIN_RADIUS, Math.min(MAX_RADIUS, radius));
    }

    static MarkerStyle defaults() {
        return new MarkerStyle(DEFAULT_OPACITY, DEFAULT_RADIUS);
    }

    static MarkerStyle read(SharedPreferences preferences) {
        return new MarkerStyle(preferences.getInt(OPACITY, DEFAULT_OPACITY),
                preferences.getInt(RADIUS, DEFAULT_RADIUS));
    }

    static float maximumOverlayAlpha(Context context) {
        if (Build.VERSION.SDK_INT < 31) return 1f;
        return context.getSystemService(InputManager.class).getMaximumObscuringOpacityForTouch();
    }

    float windowAlpha(Context context) {
        return Math.min(opacity / 100f, maximumOverlayAlpha(context));
    }

    static void draw(Canvas canvas, Paint paint, float x, float y, int radius) {
        paint.setColor(0xFF17262D);
        canvas.drawCircle(x, y, radius, paint);
        paint.setColor(0xFFF2F8F6);
        canvas.drawCircle(x, y, radius - Math.max(1f, radius / 8f), paint);
    }
}
