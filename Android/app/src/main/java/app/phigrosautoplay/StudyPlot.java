package app.phigrosautoplay;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.Rect;
import android.view.View;
import android.view.WindowManager;

import java.util.Collections;
import java.util.List;

final class StudyPlot extends View {
    private static final int WIDTH = PlaybackViewport.CHART_WIDTH, HEIGHT = PlaybackViewport.CHART_HEIGHT;
    private static final int DOT_FADE_MS = 72;
    private static final int CHORD_GOLD = 0xFFFFD678;
    private static final int[] COLORS = {0xFF9CE6CB, 0xFFC9A6F6, 0xFF93CDFE, 0xFFFFB19F,
            0xFFEAC683, 0xFF9CBBF6, 0xFFE9AED2, 0xFFA4E29C};
    private static final int[] NOTES = {0, 0xFF83CCFF, 0xFFFFD56C, 0xFF83D9FC, 0xFFFF9096};
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private List<StudyActivity.Note> notes = Collections.emptyList();
    private List<StudyTimeline.Stroke> strokes = Collections.emptyList();
    private StudyActivity.Note selected;
    private StudyScene scene;
    private int playhead;
    private boolean touchDots;
    private boolean chordHints = true;

    StudyPlot(Context context) {
        super(context);
        AppUi ui = new AppUi(context);
        setBackground(AppUi.shape(0xFF0B141B, AppUi.LINE, ui.dp(10), ui.dp(1)));
        setContentDescription("触点轨迹");
    }

    void display(List<StudyActivity.Note> notes, StudyActivity.Note selected, List<StudyTimeline.Stroke> strokes) {
        this.notes = notes;
        this.selected = selected;
        this.strokes = strokes;
        setContentDescription("Combo " + selected.combo() + " · 触点轨迹");
        invalidate();
    }

    void displayScene(StudyScene scene, int time) {
        this.scene = scene;
        this.playhead = time;
        invalidate();
    }

    void setTouchDots(boolean touchDots) {
        this.touchDots = touchDots;
        invalidate();
    }

    void setChordHints(boolean chordHints) {
        this.chordHints = chordHints;
        invalidate();
    }

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        int width = MeasureSpec.getSize(widthSpec);
        Rect screen = PlaybackViewport.screenBounds(getContext().getSystemService(WindowManager.class));
        int longSide = Math.max(screen.width(), screen.height());
        int shortSide = Math.min(screen.width(), screen.height());
        float ratio = shortSide > 0 ? shortSide / (float) longSide : HEIGHT / (float) WIDTH;
        setMeasuredDimension(width, resolveSize(Math.round(width * ratio), heightSpec));
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        if (selected == null || getWidth() == 0 || getHeight() == 0) return;
        PlaybackViewport viewport = new PlaybackViewport(getWidth(), getHeight());
        canvas.save();
        canvas.translate(viewport.left, viewport.top);
        canvas.scale(viewport.scale, viewport.scale);
        canvas.clipRect(0, 0, WIDTH, HEIGHT);
        canvas.drawColor(0xFF14242D);
        paint.setColor(0xFF223640);
        paint.setStrokeWidth(2);
        for (int x = 160; x < WIDTH; x += 160) canvas.drawLine(x, 0, x, HEIGHT, paint);
        for (int y = 120; y < HEIGHT; y += 120) canvas.drawLine(0, y, WIDTH, y, paint);
        if (scene != null) drawChart(canvas);

        StudyTimeline.Stroke focused = null;
        for (StudyTimeline.Stroke stroke : strokes) {
            if (containsAnchor(stroke) && (focused == null || stroke.points().get(0).time() == selected.anchor())) {
                focused = stroke;
            }
        }
        for (StudyTimeline.Stroke stroke : strokes) if (stroke != focused) drawStroke(canvas, stroke, false);
        if (focused != null) drawStroke(canvas, focused, true);
        if (scene == null) {
            for (StudyActivity.Note note : notes) drawFallbackNote(canvas, note);
        } else {
            for (StudyScene.Key key : scene.keys()) {
                if (key.combo() == selected.combo()) drawLabel(canvas, key.combo(), key.x(), key.y());
            }
        }
        canvas.restore();
    }

    private void drawChart(Canvas canvas) {
        paint.setColor(0x58EC7578);
        canvas.drawPath(scene.blocked(), paint);
        paint.setStrokeWidth(3);
        paint.setStyle(Paint.Style.STROKE);
        for (StudyScene.Boundary boundary : scene.boundaries()) {
            paint.setColor(boundary.subtract() ? 0xAE7ED7C1 : 0xA8EC7578);
            canvas.drawPath(boundary.outline(), paint);
        }
        paint.setStyle(Paint.Style.FILL);

        paint.setStrokeWidth(4);
        for (StudyScene.Line line : scene.lines()) {
            if (line.opacity() <= 0) continue;
            paint.setColor(0xFFF1F5F7);
            paint.setAlpha(Math.round(255 * line.opacity()));
            float span = 800f + (float) Math.hypot(line.x() - WIDTH / 2f, line.y() - HEIGHT / 2f);
            double angle = Math.toRadians(line.angle());
            float dx = span * (float) Math.cos(angle), dy = span * (float) Math.sin(angle);
            canvas.drawLine(line.x() - dx, line.y() - dy, line.x() + dx, line.y() + dy, paint);
        }
        for (StudyScene.Key key : scene.keys()) {
            if (key.combo() != selected.combo()) drawKey(canvas, key);
        }
        for (StudyScene.Key key : scene.keys()) {
            if (key.combo() == selected.combo()) drawKey(canvas, key);
        }
    }

    private void drawKey(Canvas canvas, StudyScene.Key key) {
        if (key.type() <= 0 || key.type() >= NOTES.length) return;
        float width = key.type() == 3 ? 31 : 44;
        float height = key.type() == 2 ? 4.5f : 7;
        int alpha = Math.round(key.opacity() * (key.combo() == selected.combo() ? 255 : 215));
        boolean glow = chordHints && key.chord();
        canvas.save();
        canvas.translate(key.x(), key.y());
        canvas.rotate(key.angle());
        if (key.type() == 3) {
            double angle = Math.toRadians(key.angle());
            float end = (float) ((key.tailY() - key.y()) * Math.cos(angle)
                    - (key.tailX() - key.x()) * Math.sin(angle));
            paint.setColor(NOTES[key.type()]);
            paint.setAlpha(alpha / 2);
            canvas.drawRoundRect(-width, Math.min(0, end), width, Math.max(0, end), 5, 5, paint);
            if (glow && Math.abs(end) > height) {
                paint.setStyle(Paint.Style.STROKE);
                paint.setColor(CHORD_GOLD);
                paint.setAlpha(alpha / 2);
                paint.setStrokeWidth(3);
                canvas.drawRoundRect(-width - 1, Math.min(0, end), width + 1, Math.max(0, end), 5, 5, paint);
                paint.setStyle(Paint.Style.FILL);
            }
        }
        paint.setColor(NOTES[key.type()]);
        paint.setAlpha(alpha);
        canvas.drawRoundRect(-width, -height, width, height, 4, 4, paint);
        if (key.type() == 4) {
            paint.setColor(0xFFFFDADE);
            paint.setAlpha(alpha);
            paint.setStrokeWidth(3);
            canvas.drawLine(-10, 4, 0, -5, paint);
            canvas.drawLine(0, -5, 10, 4, paint);
        }
        if (glow) {
            paint.setColor(CHORD_GOLD);
            paint.setStyle(Paint.Style.STROKE);
            paint.setAlpha(alpha / 4);
            paint.setStrokeWidth(10);
            canvas.drawRoundRect(-width - 9, -height - 9, width + 9, height + 9, 8, 8, paint);
            paint.setAlpha(alpha);
            paint.setStrokeWidth(3);
            canvas.drawRoundRect(-width - 9, -height - 9, width + 9, height + 9, 8, 8, paint);
            paint.setStyle(Paint.Style.FILL);
        }
        if (key.combo() == selected.combo()) {
            paint.setColor(0xFFEAF5EE);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(3);
            canvas.drawRoundRect(-width - 5, -height - 5, width + 5, height + 5, 6, 6, paint);
            paint.setStyle(Paint.Style.FILL);
        }
        canvas.restore();
    }

    private boolean containsAnchor(StudyTimeline.Stroke stroke) {
        List<StudyTimeline.Point> points = stroke.points();
        return stroke.pointer() == selected.pointer() && points.get(0).time() <= selected.anchor()
                && selected.anchor() <= points.get(points.size() - 1).time();
    }

    private void drawStroke(Canvas canvas, StudyTimeline.Stroke stroke, boolean emphasized) {
        List<StudyTimeline.Point> points = stroke.points();
        StudyTimeline.Point start = points.get(0), end = points.get(points.size() - 1), last = start;
        StudyTimeline.Point current = null;
        paint.setColor(COLORS[Math.floorMod(stroke.pointer(), COLORS.length)]);
        paint.setStrokeWidth(emphasized ? 8 : 4);
        paint.setStrokeCap(Paint.Cap.ROUND);
        for (StudyTimeline.Point point : points) {
            paint.setAlpha(point.time() <= playhead ? (emphasized ? 255 : 165) : (emphasized ? 105 : 70));
            if (point.x() != last.x() || point.y() != last.y()) {
                canvas.drawLine(last.x(), last.y(), point.x(), point.y(), paint);
            }
            if (point.time() <= playhead) current = point;
            last = point;
        }
        if (touchDots) {
            // 短点按可能在两帧之间结束，保留一小段淡出的圆点。
            long releasedFor = stroke.ended() ? (long) playhead - end.time() : -1;
            if (current != null && releasedFor < DOT_FADE_MS) {
                float fade = releasedFor < 0 ? 1 : 1 - releasedFor / (float) DOT_FADE_MS;
                paint.setAlpha(Math.round((emphasized ? 170 : 140) * fade));
                canvas.drawCircle(current.x(), current.y(), emphasized ? 19 : 14, paint);
            }
            return;
        }
        if (stroke.began()) {
            paint.setAlpha(start.time() <= playhead ? 230 : 120);
            canvas.drawCircle(start.x(), start.y(), 9, paint);
        }
        if (stroke.ended()) {
            paint.setAlpha(end.time() <= playhead ? 230 : 120);
            float x = end.x(), y = end.y();
            canvas.drawLine(x - 10, y - 10, x + 10, y + 10, paint);
            canvas.drawLine(x + 10, y - 10, x - 10, y + 10, paint);
        }
        if (current != null && (!stroke.ended() || playhead < end.time())) {
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(5);
            paint.setAlpha(255);
            canvas.drawCircle(current.x(), current.y(), emphasized ? 19 : 14, paint);
            paint.setStyle(Paint.Style.FILL);
        }
    }

    private void drawFallbackNote(Canvas canvas, StudyActivity.Note note) {
        boolean emphasized = note.combo() == selected.combo();
        paint.setColor(NOTES[note.type()]);
        paint.setAlpha(emphasized ? 255 : 140);
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(emphasized ? 7 : 4);
        canvas.drawCircle(note.x(), note.y(), emphasized ? 23 : 14, paint);
        paint.setStyle(Paint.Style.FILL);
        if (emphasized) drawLabel(canvas, note.combo(), note.x(), note.y());
    }

    private void drawLabel(Canvas canvas, int combo, float x, float y) {
        paint.setTextSize(35);
        paint.setColor(0xFFF4F8F6);
        float labelX = Math.max(10, Math.min(WIDTH - 140, x - 16));
        float head = Math.max(30, Math.min(HEIGHT - 16, y < 64 ? y + 50 : y - 27));
        canvas.drawText("#" + combo, labelX, head, paint);
    }
}
