package app.phigrosautoplay;

import android.os.ParcelFileDescriptor;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.MotionEvent;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.IOException;
import java.lang.reflect.Method;
import java.util.ArrayDeque;
import java.util.LinkedHashMap;
import java.util.Map;

public final class TouchPlayer extends ITouchPlayer.Stub {
    private static final int MAX_POINTERS = 10;
    private static final int MAGIC = 0x50484931;
    private static final long FOREGROUND_INTERVAL_MS = 32;
    private static final long SHORT_TOUCH_MS = 70;
    private static final int MAX_RECENT_MARKERS = 32;
    private static final float[] NO_MARKERS = new float[0];
    private final Map<Integer, Contact> active = new LinkedHashMap<>();
    private final Map<Integer, Position> planned = new LinkedHashMap<>();
    private final ArrayDeque<TouchMarker> recentMarkers = new ArrayDeque<>();
    private final ForegroundTask foreground = new ForegroundTask();
    private final MotionEvent.PointerProperties[] properties = new MotionEvent.PointerProperties[MAX_POINTERS];
    private final MotionEvent.PointerCoords[] coordinates = new MotionEvent.PointerCoords[MAX_POINTERS];
    private Plan plan;
    private boolean playing;
    private boolean manual;
    private boolean selfTest;
    private boolean touchMarkersEnabled;
    private ForegroundTask.Snapshot target;
    private long generation;
    private long downTime;
    private String error = "";
    private Method inject;
    private Object manager;

    public TouchPlayer() {
        for (int index = 0; index < MAX_POINTERS; index++) {
            properties[index] = new MotionEvent.PointerProperties();
            properties[index].toolType = MotionEvent.TOOL_TYPE_FINGER;
            coordinates[index] = new MotionEvent.PointerCoords();
            coordinates[index].size = 1;
        }
    }

    @Override
    public void prepare(ParcelFileDescriptor file) {
        Plan replacement;
        try (DataInputStream data = new DataInputStream(new BufferedInputStream(
                new ParcelFileDescriptor.AutoCloseInputStream(file)))) {
            replacement = new Plan(data);
        } catch (IOException e) {
            throw new IllegalArgumentException("无法读取触摸计划", e);
        }
        synchronized (this) {
            stop();
            plan = replacement;
            error = "";
        }
    }

    @Override
    public synchronized boolean start(long anchorTime, int width, int height, String appPackage,
                                      boolean runSelfTest, boolean startManual, boolean showTouchMarkers) {
        if (plan == null || playing) return false;
        if (width <= 0 || height <= 0) throw new IllegalArgumentException("无法读取屏幕大小");
        error = "";
        ForegroundTask.Snapshot current = readForeground();
        if (current == null || !current.canStart(appPackage, runSelfTest)) {
            if (error.isEmpty()) error = runSelfTest ? "请在触控自检页面开始。" : "请先切到 Phigros，再点开始。";
            return false;
        }
        Plan selected = plan;
        PlaybackViewport viewport = new PlaybackViewport(width, height);
        long run = ++generation;
        playing = true;
        // 先设定击打者，再启动时间轴，避免手先打时发出首拍或 Flick 的预备触点。
        manual = startManual && !runSelfTest;
        selfTest = runSelfTest;
        setTouchMarkersEnabled(showTouchMarkers);
        target = current;
        new Thread(() -> play(selected, anchorTime, viewport, run), "phigros-player").start();
        return true;
    }

    private void play(Plan selected, long anchor, PlaybackViewport viewport, long run) {
        try {
            int index = 0;
            Map<Integer, Integer> prepared = new LinkedHashMap<>();
            // 首音符之前的 Flick 只恢复最后的位置，避免点击开始后突发发送预备动作。
            while (index < selected.times.length && selected.times[index] < selected.firstNote) {
                if (selected.actions[index] == 1) prepared.remove(selected.ids[index]);
                else prepared.put(selected.ids[index], index);
                index++;
            }
            long nextForegroundCheck;
            synchronized (this) {
                if (run != generation || !checkForeground()) return;
                nextForegroundCheck = SystemClock.uptimeMillis() + FOREGROUND_INTERVAL_MS;
                for (int previous : prepared.values()) send(selected, previous, viewport, 0);
            }
            while (index < selected.times.length) {
                synchronized (this) {
                    if (run != generation) return;
                    long now = SystemClock.uptimeMillis();
                    if (now >= nextForegroundCheck) {
                        if (!checkForeground()) return;
                        now = SystemClock.uptimeMillis();
                        nextForegroundCheck = now + FOREGROUND_INTERVAL_MS;
                    }
                    long untilEvent = anchor + ((long) selected.times[index] - selected.firstNote) - now;
                    if (untilEvent > 0) {
                        // 谱面有空档或处于手打时，也按同一频率检查前台。
                        wait(Math.min(untilEvent, nextForegroundCheck - now));
                        continue;
                    }
                    send(selected, index, viewport, selected.actions[index]);
                    index++;
                }
            }
        } catch (Exception e) {
            synchronized (this) {
                if (run == generation) error = "触摸发送失败。检查 Shizuku 是否仍在运行。";
            }
            android.util.Log.e("PhigrosAutoplay", "Touch playback failed", e);
        } finally {
            synchronized (this) {
                if (run == generation) {
                    releaseTouches();
                    if (!error.isEmpty()) recentMarkers.clear();
                    planned.clear();
                    playing = false;
                    manual = false;
                    target = null;
                }
            }
        }
    }

    private void send(Plan selected, int index, PlaybackViewport viewport, int action) throws Exception {
        int id = selected.ids[index];
        float x = viewport.x(selected.x[index]);
        float y = viewport.y(selected.y[index]);
        if (action == 1) {
            planned.remove(id);
        } else {
            Position point = planned.computeIfAbsent(id, unused -> new Position());
            point.x = x;
            point.y = y;
        }
        if (!manual) injectTouch(id, x, y, action);
    }

    private void injectTouch(int id, float x, float y, int action) throws Exception {
        Contact contact = active.get(id);
        if (action == 0) {
            if (contact != null || active.size() >= MAX_POINTERS) {
                throw new IllegalStateException("触点状态无效");
            }
            contact = new Contact(nextAndroidId(), SystemClock.uptimeMillis());
            if (active.isEmpty()) downTime = contact.pressedAt;
            active.put(id, contact);
        } else if (contact == null) {
            throw new IllegalStateException("找不到按下的触点");
        }

        contact.x = x;
        contact.y = y;
        if (action == 2) {
            emit(MotionEvent.ACTION_MOVE, -1);
            return;
        }
        int pointerIndex = 0;
        for (int trackedId : active.keySet()) {
            if (trackedId == id) break;
            pointerIndex++;
        }
        if (action == 0) {
            emit(active.size() == 1 ? MotionEvent.ACTION_DOWN : MotionEvent.ACTION_POINTER_DOWN
                    | (pointerIndex << MotionEvent.ACTION_POINTER_INDEX_SHIFT), -1);
        } else {
            emit(active.size() == 1 ? MotionEvent.ACTION_UP : MotionEvent.ACTION_POINTER_UP
                    | (pointerIndex << MotionEvent.ACTION_POINTER_INDEX_SHIFT), pointerIndex);
            active.remove(id);
            if (touchMarkersEnabled) {
                long now = SystemClock.uptimeMillis();
                // 短按可能在同一画面帧内完成，保留一个短暂的标记。
                if (now - contact.pressedAt < SHORT_TOUCH_MS) {
                    if (recentMarkers.size() == MAX_RECENT_MARKERS) recentMarkers.removeFirst();
                    recentMarkers.addLast(new TouchMarker(x, y, now + SHORT_TOUCH_MS));
                }
            }
        }
    }

    private int nextAndroidId() {
        int used = 0;
        for (Contact contact : active.values()) used |= 1 << contact.androidId;
        return Integer.numberOfTrailingZeros(~used);
    }

    private void emit(int action, int releasedIndex) throws Exception {
        int index = 0;
        for (Contact contact : active.values()) {
            properties[index].id = contact.androidId;
            coordinates[index].x = contact.x;
            coordinates[index].y = contact.y;
            coordinates[index].pressure = index == releasedIndex ? 0 : 1;
            index++;
        }
        if (inject == null) {
            Class<?> type;
            try {
                type = Class.forName("android.hardware.input.InputManagerGlobal");
            } catch (ClassNotFoundException e) {
                type = Class.forName("android.hardware.input.InputManager");
            }
            manager = type.getMethod("getInstance").invoke(null);
            inject = type.getMethod("injectInputEvent", InputEvent.class, int.class);
        }
        MotionEvent event = MotionEvent.obtain(downTime, SystemClock.uptimeMillis(), action,
                active.size(), properties, coordinates, 0, 0, 1f, 1f, 0, 0, InputDevice.SOURCE_TOUCHSCREEN, 0);
        try {
            if (!Boolean.TRUE.equals(inject.invoke(manager, event, 0))) {
                throw new IllegalStateException("系统拒绝了触摸事件");
            }
        } finally {
            event.recycle();
        }
    }

    private void releaseTouches() {
        // 一次 CANCEL 结束所有活动触点，避免停止时继续播放未到点的动作。
        if (!active.isEmpty()) {
            try {
                emit(MotionEvent.ACTION_CANCEL, -1);
            } catch (Exception e) {
                android.util.Log.w("PhigrosAutoplay", "Touch cleanup failed", e);
            } finally {
                active.clear();
            }
        }
    }

    @Override
    public synchronized void stop() {
        generation++;
        playing = false;
        manual = false;
        target = null;
        releaseTouches();
        setTouchMarkersEnabled(false);
        planned.clear();
        notifyAll();
    }

    @Override
    public synchronized boolean setManual(boolean enabled) {
        if (!playing) return false;
        if (manual == enabled) return true;
        manual = enabled;
        if (enabled) {
            releaseTouches();
            recentMarkers.clear();
            return true;
        }
        if (!checkForeground()) {
            stop();
            return false;
        }
        // 手打期间时间轴继续走。接回时只恢复当前仍应按住的触点。
        try {
            for (Map.Entry<Integer, Position> entry : planned.entrySet()) {
                Position point = entry.getValue();
                injectTouch(entry.getKey(), point.x, point.y, 0);
            }
            return true;
        } catch (Exception e) {
            android.util.Log.e("PhigrosAutoplay", "Cannot resume touches", e);
            error = "无法恢复程序打。请检查 Shizuku 是否仍在运行。";
            stop();
            return false;
        }
    }

    @Override
    public synchronized void setTouchMarkersEnabled(boolean enabled) {
        touchMarkersEnabled = enabled;
        recentMarkers.clear();
    }

    @Override
    public synchronized float[] getTouchMarkers() {
        if (!touchMarkersEnabled || manual) return NO_MARKERS;
        long now = SystemClock.uptimeMillis();
        while (!recentMarkers.isEmpty() && recentMarkers.getFirst().expiresAt <= now) {
            recentMarkers.removeFirst();
        }
        if (recentMarkers.isEmpty() && active.isEmpty()) return NO_MARKERS;
        float[] points = new float[(recentMarkers.size() + active.size()) * 2];
        int index = 0;
        for (TouchMarker marker : recentMarkers) {
            points[index++] = marker.x;
            points[index++] = marker.y;
        }
        for (Contact contact : active.values()) {
            points[index++] = contact.x;
            points[index++] = contact.y;
        }
        return points;
    }

    private ForegroundTask.Snapshot readForeground() {
        try {
            return foreground.read();
        } catch (ReflectiveOperationException | RuntimeException e) {
            error = "无法确认当前前台应用，已停止发送触摸。";
            android.util.Log.w("PhigrosAutoplay", "Foreground task unavailable", e);
            return null;
        }
    }

    private boolean checkForeground() {
        if (target.matches(readForeground(), selfTest)) return true;
        if (error.isEmpty()) error = "已离开演奏应用，播放已停止。";
        return false;
    }

    @Override
    public synchronized boolean isPlaying() {
        return playing;
    }

    @Override
    public synchronized String getError() {
        return error;
    }

    @Override
    public synchronized void destroy() {
        stop();
        System.exit(0);
    }

    private static final class Contact {
        private final int androidId;
        private final long pressedAt;
        private float x, y;

        private Contact(int androidId, long pressedAt) {
            this.androidId = androidId;
            this.pressedAt = pressedAt;
        }
    }

    private static final class TouchMarker {
        private final float x, y;
        private final long expiresAt;

        private TouchMarker(float x, float y, long expiresAt) {
            this.x = x;
            this.y = y;
            this.expiresAt = expiresAt;
        }
    }

    private static final class Position {
        private float x, y;
    }

    private static final class Plan {
        private final int firstNote;
        private final int[] times, ids;
        private final float[] x, y;
        private final byte[] actions;

        private Plan(DataInputStream data) throws IOException {
            if (data.readInt() != MAGIC) throw new IOException("未知触摸计划格式");
            firstNote = data.readInt();
            int count = data.readInt();
            if (count <= 0 || count > 4_000_000) throw new IOException("触摸计划大小无效");
            times = new int[count];
            ids = new int[count];
            x = new float[count];
            y = new float[count];
            actions = new byte[count];
            for (int i = 0; i < count; i++) {
                times[i] = data.readInt();
                ids[i] = data.readInt();
                x[i] = data.readFloat();
                y[i] = data.readFloat();
                actions[i] = data.readByte();
                if (actions[i] < 0 || actions[i] > 2 || !Float.isFinite(x[i]) || !Float.isFinite(y[i])
                        || (i > 0 && times[i] < times[i - 1])) throw new IOException("触摸事件无效");
            }
        }
    }
}
