package app.phigrosautoplay;

import android.graphics.Path;

import org.json.JSONArray;
import org.json.JSONException;

import java.util.ArrayList;
import java.util.List;

record StudyScene(List<Line> lines, List<Key> keys, List<Boundary> boundaries, Path blocked) {
    record Line(float x, float y, float angle, float opacity) { }
    record Key(int combo, int type, float x, float y, float angle, float tailX, float tailY,
               float opacity, boolean chord) { }
    record Boundary(Path outline, boolean subtract) { }

    static StudyScene read(String json) throws JSONException {
        JSONArray frame = new JSONArray(json);
        List<Line> lines = new ArrayList<>();
        JSONArray lineRows = frame.getJSONArray(0);
        for (int i = 0; i < lineRows.length(); i++) {
            JSONArray line = lineRows.getJSONArray(i);
            lines.add(new Line(value(line, 0), value(line, 1), value(line, 2), value(line, 3)));
        }
        List<Key> keys = new ArrayList<>();
        JSONArray keyRows = frame.getJSONArray(1);
        for (int i = 0; i < keyRows.length(); i++) {
            JSONArray key = keyRows.getJSONArray(i);
            keys.add(new Key(key.getInt(0), key.getInt(1), value(key, 2), value(key, 3), value(key, 4),
                    value(key, 5), value(key, 6), value(key, 7), key.optBoolean(8, false)));
        }
        Path union = new Path(), subtract = new Path(), inside = new Path(), subtractInside = new Path();
        List<Boundary> boundaries = new ArrayList<>();
        JSONArray areaRows = frame.getJSONArray(2);
        for (int i = 0; i < areaRows.length(); i++) {
            JSONArray area = areaRows.getJSONArray(i);
            boolean hole = area.getBoolean(0);
            Path shape = polygon(area.getJSONArray(1));
            Path hitShape = polygon(area.getJSONArray(2));
            if (hole) {
                subtract.op(shape, Path.Op.XOR);
                subtractInside.op(hitShape, Path.Op.XOR);
            } else {
                union.op(shape, Path.Op.UNION);
                inside.op(hitShape, Path.Op.UNION);
            }
            boundaries.add(new Boundary(shape, hole));
        }
        union.op(subtract, Path.Op.XOR);
        inside.op(subtractInside, Path.Op.XOR);
        union.op(inside, Path.Op.INTERSECT);
        return new StudyScene(lines, keys, boundaries, union);
    }

    private static Path polygon(JSONArray points) throws JSONException {
        Path path = new Path();
        if (points.length() == 8) {
            path.moveTo(value(points, 0), value(points, 1));
            for (int index = 2; index < 8; index += 2) {
                path.lineTo(value(points, index), value(points, index + 1));
            }
            path.close();
        }
        return path;
    }

    private static float value(JSONArray row, int index) throws JSONException {
        float result = (float) row.getDouble(index);
        if (!Float.isFinite(result)) throw new JSONException("谱面图层坐标无效");
        return result;
    }
}
