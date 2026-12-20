package app.phigrosautoplay;

import android.graphics.Point;
import android.graphics.Rect;
import android.os.Build;
import android.view.WindowManager;

final class PlaybackViewport {
    static final int CHART_WIDTH = 1280;
    static final int CHART_HEIGHT = 720;
    final float scale, left, top;
    private final int width, height;

    PlaybackViewport(int width, int height) {
        this.width = width;
        this.height = height;
        scale = Math.min(width / (float) CHART_WIDTH, height / (float) CHART_HEIGHT);
        left = (width - CHART_WIDTH * scale) / 2;
        top = (height - CHART_HEIGHT * scale) / 2;
    }

    float x(float chartX) { return Math.max(0, Math.min(width - 1, left + chartX * scale)); }
    float y(float chartY) { return Math.max(0, Math.min(height - 1, top + chartY * scale)); }

    static Rect screenBounds(WindowManager windows) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            Rect bounds = windows.getMaximumWindowMetrics().getBounds();
            if (!bounds.isEmpty()) return bounds;
        }
        Point size = new Point();
        windows.getDefaultDisplay().getRealSize(size);
        return new Rect(0, 0, size.x, size.y);
    }
}
