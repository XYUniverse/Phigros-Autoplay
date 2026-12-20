package app.phigrosautoplay;

import java.io.BufferedInputStream;
import java.io.DataInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/** A sparse index into the playback file, including contacts held across each checkpoint. */
final class StudyTimeline {
    private static final int MAGIC = 0x50484931;
    private static final int HEADER = 12;
    private static final int EVENT = 17;
    private static final int STRIDE = 2048;
    private static final int DOWN = 0, UP = 1, MOVE = 2;
    private final File file;
    private final int count;
    final int firstTime, lastTime;
    private final List<Checkpoint> index = new ArrayList<>();

    record Point(int time, float x, float y) { }
    record Stroke(int pointer, List<Point> points, boolean began, boolean ended) { }
    private record Checkpoint(int time, int record, Map<Integer, Point> active) { }

    private static final class Contact {
        final List<Point> points = new ArrayList<>();
        final boolean began;

        Contact(Point start, boolean began) {
            points.add(start);
            this.began = began;
        }

        Stroke finish(int pointer, boolean ended) {
            return new Stroke(pointer, points, began, ended);
        }
    }

    StudyTimeline(File file) throws IOException {
        this.file = file;
        Map<Integer, Point> active = new HashMap<>();
        try (DataInputStream input = new DataInputStream(new BufferedInputStream(new FileInputStream(file)))) {
            if (input.readInt() != MAGIC) throw new IOException("未知触摸轨迹格式");
            input.readInt(); // 首个音符时刻
            count = input.readInt();
            if (count < 0 || count > 4_000_000 || file.length() != HEADER + (long) count * EVENT) {
                throw new IOException("触摸轨迹长度无效");
            }
            int first = 0, previous = Integer.MIN_VALUE;
            for (int row = 0; row < count; row++) {
                int time = input.readInt(), pointer = input.readInt();
                float x = input.readFloat(), y = input.readFloat();
                int action = input.readUnsignedByte();
                if (time < previous || !Float.isFinite(x) || !Float.isFinite(y) || action > MOVE) {
                    throw new IOException("触摸轨迹事件无效");
                }
                if (row == 0) first = time;
                if (row % STRIDE == 0) index.add(new Checkpoint(time, row, new HashMap<>(active)));
                update(active, pointer, time, x, y, action);
                previous = time;
            }
            firstTime = first;
            lastTime = count == 0 ? 0 : previous;
        }
    }

    private static void update(Map<Integer, Point> active, int pointer, int time, float x, float y, int action) {
        if (action == UP) active.remove(pointer);
        else if (action == DOWN || active.containsKey(pointer)) active.put(pointer, new Point(time, x, y));
    }

    List<Stroke> window(int begin, int end) throws IOException {
        List<Stroke> strokes = new ArrayList<>();
        if (index.isEmpty()) return strokes;
        int low = 0, high = index.size();
        while (low < high) {
            int mid = (low + high) / 2;
            if (index.get(mid).time < begin) low = mid + 1;
            else high = mid;
        }
        Checkpoint start = index.get(Math.max(0, low - 1));
        Map<Integer, Point> active = new HashMap<>(start.active);
        Map<Integer, Contact> viewed = new HashMap<>();
        try (FileInputStream fileInput = new FileInputStream(file)) {
            fileInput.getChannel().position(HEADER + (long) start.record * EVENT);
            try (DataInputStream input = new DataInputStream(new BufferedInputStream(fileInput))) {
                for (int row = start.record; row < count; row++) {
                    int time = input.readInt();
                    if (time > end) break;
                    int pointer = input.readInt();
                    float x = input.readFloat(), y = input.readFloat();
                    int action = input.readUnsignedByte();
                    if (time < begin) {
                        update(active, pointer, time, x, y, action);
                        continue;
                    }
                    if (!active.isEmpty()) {
                        active.forEach((id, point) -> viewed.put(id,
                                new Contact(new Point(begin, point.x, point.y), false)));
                        active.clear();
                    }
                    Point point = new Point(time, x, y);
                    if (action == DOWN) {
                        Contact old = viewed.put(pointer, new Contact(point, true));
                        if (old != null) strokes.add(old.finish(pointer, false));
                        continue;
                    }
                    Contact contact = viewed.get(pointer);
                    if (contact != null) {
                        contact.points.add(point);
                        if (action == UP) {
                            viewed.remove(pointer);
                            strokes.add(contact.finish(pointer, true));
                        }
                    }
                }
            }
        }
        // 没有命中窗口内事件时，之前按下的触点仍可能在这一段按着。
        active.forEach((id, point) -> viewed.put(id, new Contact(new Point(begin, point.x, point.y), false)));
        viewed.forEach((pointer, contact) -> {
            Point last = contact.points.get(contact.points.size() - 1);
            contact.points.add(new Point(end, last.x, last.y));
            strokes.add(contact.finish(pointer, false));
        });
        return strokes;
    }
}
