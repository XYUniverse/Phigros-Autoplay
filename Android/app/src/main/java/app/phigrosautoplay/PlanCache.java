package app.phigrosautoplay;

import android.content.Context;
import android.content.SharedPreferences;

import java.io.File;
import java.io.IOException;
import java.util.Arrays;
import java.util.Comparator;
import java.util.HashMap;
import java.util.Map;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class PlanCache {
    static final String SMART = "smart";
    static final String AGGRESSIVE = "algo2";
    static final String CONSERVATIVE = "algo1";
    private static final String EXTENDED_FLICK_PREFIX = "plan-v11-smart-";
    private static final Pattern FILE_NAME = Pattern.compile(
            "plan-v([1-9][0-9]*)-(algo[12]|smart)-([0-9a-f]{64})(-mirror)?\\.bin");

    private PlanCache() { }

    static synchronized File file(Context context, String algorithm, String hash, boolean mirrored)
            throws IOException {
        String suffix = mirrored ? "-mirror.bin" : ".bin";
        String name = "plan-v" + versionFor(algorithm) + "-" + algorithm + "-" + hash + suffix;
        File directory = directory(context);
        File target = new File(directory, name);
        if (target.isFile()) return target;

        File legacy = new File(context.getCacheDir(), name);
        if (!directory.isDirectory() && !directory.mkdirs()) {
            if (legacy.isFile()) return legacy;
            throw new IOException("无法创建谱面规划目录。");
        }
        if (legacy.isFile() && !legacy.renameTo(target)) return legacy;
        return target;
    }

    static synchronized void migrate(Context context) {
        File directory = directory(context);
        if (!directory.isDirectory() && !directory.mkdirs()) return;
        for (File legacy : plansIn(context.getCacheDir())) {
            File target = new File(directory, legacy.getName());
            if (!target.exists()) legacy.renameTo(target);
        }
    }

    static synchronized File find(Context context, String name) {
        if (name == null || !FILE_NAME.matcher(name).matches()) return null;
        File stored = new File(directory(context), name);
        if (stored.isFile()) return stored;
        File legacy = new File(context.getCacheDir(), name);
        return legacy.isFile() ? legacy : null;
    }

    static String preferredName(String name) {
        if (name != null && name.startsWith(EXTENDED_FLICK_PREFIX)) {
            return "plan-v" + versionFor(SMART) + "-" + SMART + "-"
                    + name.substring(EXTENDED_FLICK_PREFIX.length());
        }
        return name;
    }

    static synchronized File[] list(Context context) {
        Map<String, File> entries = new HashMap<>();
        for (File plan : plansIn(context.getCacheDir())) entries.put(plan.getName(), plan);
        for (File plan : plansIn(directory(context))) entries.put(plan.getName(), plan);
        File[] plans = entries.values().toArray(new File[0]);
        Arrays.sort(plans, Comparator.comparingLong(File::lastModified).reversed().thenComparing(File::getName));
        return plans;
    }

    static void rememberName(Context context, File plan, String name) {
        if (name != null) names(context).edit().putString(plan.getName(), name).apply();
    }

    static String name(Context context, File plan) {
        String title = names(context).getString(plan.getName(), null);
        if (title != null) return title;
        Matcher fields = FILE_NAME.matcher(plan.getName());
        return fields.matches() ? "未命名规划 " + fields.group(3).substring(0, 8) : plan.getName();
    }

    static String label(Context context, File plan) {
        Matcher fields = FILE_NAME.matcher(plan.getName());
        if (!fields.matches()) return plan.getName();
        return name(context, plan) + " · " + algorithmLabel(fields.group(2))
                + (fields.group(4) == null ? "" : " · 镜像")
                + (plan.getName().startsWith(EXTENDED_FLICK_PREFIX) ? " · V1.3.5 轨迹"
                    : versionFor(fields.group(2)).equals(fields.group(1)) ? "" : " · 旧版");
    }

    private static String versionFor(String algorithm) {
        return switch (algorithm) {
            case SMART -> "12";
            case AGGRESSIVE -> "9";
            default -> "";
        };
    }

    static String algorithmLabel(String algorithm) {
        return switch (algorithm) {
            case SMART -> "智能（推荐）";
            case AGGRESSIVE -> "激进";
            default -> "保守";
        };
    }

    static File studyDirectory(Context context, File plan) {
        return new File(new File(context.getFilesDir(), "studies"), plan.getName());
    }

    static boolean hasStudy(Context context, File plan) {
        File study = studyDirectory(context, plan);
        return new File(study, "notes.json").isFile() && new File(study, "source.json").isFile();
    }

    static synchronized boolean delete(Context context, File plan) {
        String name = plan.getName();
        File directory = directory(context), cache = context.getCacheDir();
        if (!FILE_NAME.matcher(name).matches()
                || !(directory.equals(plan.getParentFile()) || cache.equals(plan.getParentFile()))) return false;
        File study = studyDirectory(context, plan);
        File[] files = study.listFiles();
        if (files != null) {
            for (File file : files) if (!file.delete() && file.exists()) return false;
        }
        if (study.exists() && !study.delete()) return false;
        File legacy = new File(cache, name);
        if (legacy.exists() && !legacy.delete()) return false;
        File stored = new File(directory, name);
        if (stored.exists() && !stored.delete()) return false;
        names(context).edit().remove(name).apply();
        return true;
    }

    private static File directory(Context context) {
        return new File(context.getFilesDir(), "plans");
    }

    private static File[] plansIn(File directory) {
        File[] plans = directory.listFiles(file -> file.isFile() && FILE_NAME.matcher(file.getName()).matches());
        return plans == null ? new File[0] : plans;
    }

    private static SharedPreferences names(Context context) {
        return context.getSharedPreferences("plan_names", Context.MODE_PRIVATE);
    }
}
