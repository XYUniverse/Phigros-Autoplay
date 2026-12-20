package app.phigrosautoplay;

import android.content.ComponentName;

import java.lang.reflect.Method;

final class ForegroundTask {
    private static final int ACTIVITY_TYPE_HOME = 2;
    private static final int ACTIVITY_TYPE_RECENTS = 3;
    private static final String TEST_ACTIVITY = "app.phigrosautoplay.TouchTestActivity";
    private Object manager;
    private Method focusedTask;

    Snapshot read() throws ReflectiveOperationException {
        if (focusedTask == null) {
            Class<?> managerType = Class.forName("android.app.ActivityTaskManager");
            Class<?> serviceType = Class.forName("android.app.IActivityTaskManager");
            Object service = managerType.getMethod("getService").invoke(null);
            Method query;
            try {
                query = serviceType.getMethod("getFocusedRootTaskInfo");
            } catch (NoSuchMethodException olderAndroid) {
                query = serviceType.getMethod("getFocusedStackInfo");
            }
            manager = service;
            focusedTask = query;
        }
        Object task = focusedTask.invoke(manager);
        if (task == null) return null;
        Class<?> taskType = task.getClass();
        ComponentName top = (ComponentName) taskType.getField("topActivity").get(task);
        int display = taskType.getField("displayId").getInt(task);
        Object configuration = taskType.getField("configuration").get(task);
        Object window = configuration.getClass().getField("windowConfiguration").get(configuration);
        int activityType = (Integer) window.getClass().getMethod("getActivityType").invoke(window);
        return new Snapshot(top, display, activityType);
    }

    static final class Snapshot {
        private final ComponentName top;
        private final int display;
        private final int activityType;

        Snapshot(ComponentName top, int display, int activityType) {
            this.top = top;
            this.display = display;
            this.activityType = activityType;
        }

        private boolean isAvailable() {
            return top != null && display == 0 && activityType != ACTIVITY_TYPE_HOME && activityType != ACTIVITY_TYPE_RECENTS;
        }

        boolean canStart(String appPackage, boolean selfTest) {
            if (!isAvailable()) return false;
            boolean ownApp = top.getPackageName().equals(appPackage);
            return selfTest ? ownApp && TEST_ACTIVITY.equals(top.getClassName()) : !ownApp;
        }

        boolean matches(Snapshot current, boolean selfTest) {
            return current != null && current.isAvailable() && top.getPackageName().equals(current.top.getPackageName())
                    && (!selfTest || top.equals(current.top));
        }
    }
}
