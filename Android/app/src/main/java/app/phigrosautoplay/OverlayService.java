package app.phigrosautoplay;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.app.KeyguardManager;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.ServiceConnection;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.content.res.ColorStateList;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.RippleDrawable;
import android.os.Handler;
import android.os.Build;
import android.os.IBinder;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.os.RemoteException;
import android.os.SystemClock;
import android.provider.Settings;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.KeyCharacterMap;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import java.io.File;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

import rikka.shizuku.Shizuku;

public final class OverlayService extends Service {
    static final String PLAN_PATH = "planPath";
    static final String PLAN_NAME = "planName";
    static final String SELF_TEST = "selfTest";
    private static final String CHANNEL = "playback";
    private static final int NOTIFICATION = 21;
    private static final int PLAYER_VERSION = 5;
    private static String armedPlanPath;
    private final Handler main = new Handler(Looper.getMainLooper());
    private final ExecutorService background = Executors.newSingleThreadExecutor();
    private final Runnable playbackCheck = this::checkPlayback;
    private ITouchPlayer player;
    private Shizuku.UserServiceArgs serviceArgs;
    private WindowManager windows;
    private LinearLayout panel;
    private TouchMarkerView touchMarkerView;
    private TextView startStop, switchMode, chartLabel;
    private WindowManager.LayoutParams layout;
    private String path, chartName;
    private int revision;
    private boolean bound, ready, playing, manual, selfTest, closed;
    private SharedPreferences preferences;
    private final SharedPreferences.OnSharedPreferenceChangeListener preferencesChanged = (store, key) -> {
        if (SettingsActivity.SHOW_CHART_NAME.equals(key)) updatePanel();
        if (SettingsActivity.SHOW_TOUCH_MARKERS.equals(key) || MarkerStyle.OPACITY.equals(key)) {
            updateTouchMarkerPreference();
        } else if (MarkerStyle.RADIUS.equals(key)) {
            updateTouchMarkerWindow();
        }
    };
    private final BroadcastReceiver screenOff = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            if (playing) stopPlayback();
        }
    };

    static void disarmIfUsing(Context context, File plan) {
        if (plan.getAbsolutePath().equals(armedPlanPath)) {
            context.stopService(new Intent(context, OverlayService.class));
        }
    }

    private final ServiceConnection connection = new ServiceConnection() {
        @Override
        public void onServiceConnected(ComponentName name, IBinder binder) {
            if (closed) return;
            player = ITouchPlayer.Stub.asInterface(binder);
            prepare();
        }
        @Override
        public void onServiceDisconnected(ComponentName name) {
            player = null;
            updateTouchMarkerWindow();
            showMessage("Shizuku 连接已断开");
            stopSelf();
        }
    };

    @Override
    public void onCreate() {
        super.onCreate();
        preferences = SettingsActivity.preferences(this);
        preferences.registerOnSharedPreferenceChangeListener(preferencesChanged);
        IntentFilter screenEvents = new IntentFilter(Intent.ACTION_SCREEN_OFF);
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(screenOff, screenEvents, RECEIVER_NOT_EXPORTED);
        else registerReceiver(screenOff, screenEvents);
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null) {
            stopSelf();
            return START_NOT_STICKY;
        }
        path = intent.getStringExtra(PLAN_PATH);
        chartName = intent.getStringExtra(PLAN_NAME);
        selfTest = intent.getBooleanExtra(SELF_TEST, false);
        makeChannel();
        if (android.os.Build.VERSION.SDK_INT >= 34) {
            startForeground(NOTIFICATION, notification(), android.content.pm.ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
        } else {
            startForeground(NOTIFICATION, notification());
        }
        if (path == null || !new File(path).isFile() || !Settings.canDrawOverlays(this)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        armedPlanPath = path;
        if (windows == null) windows = getSystemService(WindowManager.class);
        try {
            stopPlayback();
            ready = false;
            showOverlay();
            if (bound) {
                if (player != null) prepare();
            } else {
                serviceArgs = new Shizuku.UserServiceArgs(new ComponentName(this, TouchPlayer.class))
                        .processNameSuffix("touch_player").daemon(false).version(PLAYER_VERSION);
                Shizuku.bindUserService(serviceArgs, connection);
                bound = true;
            }
        } catch (RuntimeException e) {
            showMessage("无法开启悬浮窗或连接 Shizuku");
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private void prepare() {
        int request = ++revision;
        String selected = path;
        ITouchPlayer remote = player;
        background.execute(() -> {
            try (ParcelFileDescriptor file = ParcelFileDescriptor.open(new File(selected), ParcelFileDescriptor.MODE_READ_ONLY)) {
                remote.prepare(file);
                main.post(() -> {
                    if (closed || request != revision) return;
                    ready = true;
                    updatePanel();
                });
            } catch (Exception e) {
                android.util.Log.e("PhigrosAutoplay", "Cannot prepare playback", e);
                main.post(() -> {
                    if (closed || request != revision) return;
                    showMessage("触摸计划加载失败");
                    stopSelf();
                });
            }
        });
    }

    private void showOverlay() {
        if (panel == null) {
            panel = new ControlPanel();
            panel.setOrientation(LinearLayout.VERTICAL);
            panel.setGravity(Gravity.RIGHT);
            LinearLayout controls = new LinearLayout(this);
            controls.setOrientation(LinearLayout.HORIZONTAL);
            startStop = overlayButton(() -> {
                if (playing) stopPlayback();
                else startPlayback();
            });
            switchMode = overlayButton(this::toggleManual);
            decorateOverlayButton(switchMode, 0xF3233B43, AppUi.TEXT);
            LinearLayout.LayoutParams adjacent = new LinearLayout.LayoutParams(-2, -2);
            adjacent.rightMargin = dp(4);
            controls.addView(switchMode, adjacent);
            controls.addView(startStop);
            panel.addView(controls, new LinearLayout.LayoutParams(-2, -2));
            chartLabel = new TextView(this);
            chartLabel.setTextSize(11);
            chartLabel.setTextColor(AppUi.TEXT);
            chartLabel.setMaxLines(1);
            chartLabel.setEllipsize(TextUtils.TruncateAt.END);
            chartLabel.setMaxWidth(dp(170));
            chartLabel.setPadding(dp(6), dp(2), dp(6), dp(2));
            chartLabel.setBackground(AppUi.shape(0xDF17262D, AppUi.LINE, dp(6), dp(1)));
            LinearLayout.LayoutParams below = new LinearLayout.LayoutParams(-2, -2);
            below.topMargin = dp(3);
            panel.addView(chartLabel, below);
            updatePanel();
            layout = new WindowManager.LayoutParams(
                    WindowManager.LayoutParams.WRAP_CONTENT, WindowManager.LayoutParams.WRAP_CONTENT,
                    WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                            | WindowManager.LayoutParams.FLAG_SPLIT_TOUCH,
                    PixelFormat.TRANSLUCENT);
            layout.gravity = Gravity.TOP | Gravity.RIGHT;
            layout.x = dp(16);
            layout.y = dp(48);
            windows.addView(panel, layout);
        }
        updatePanel();
    }

    private TextView overlayButton(Runnable action) {
        TextView button = new TextView(this);
        button.setTextSize(14);
        button.setTypeface(Typeface.create("sans-serif-medium", Typeface.NORMAL));
        button.setGravity(Gravity.CENTER);
        button.setMinWidth(dp(52));
        button.setMinHeight(dp(44));
        button.setPadding(dp(10), 0, dp(10), 0);
        button.setOnClickListener(ignored -> action.run());
        return button;
    }

    private void decorateOverlayButton(TextView button, int fill, int text) {
        button.setTextColor(text);
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x33FFFFFF),
                AppUi.shape(fill, AppUi.LINE, dp(10), dp(1)), null));
    }

    private void updatePanel() {
        if (panel != null) {
            startStop.setText(playing ? "停止" : ready ? "开始" : "准备中");
            startStop.setEnabled(ready);
            decorateOverlayButton(startStop, playing ? 0xF3493039 : 0xF324443A,
                    playing ? 0xFFFFD6D9 : AppUi.ACCENT);
            switchMode.setText(manual ? "切换程序" : "切换手动");
            switchMode.setVisibility(playing ? View.VISIBLE : View.GONE);
            chartLabel.setText(chartName);
            chartLabel.setVisibility(!selfTest && !TextUtils.isEmpty(chartName)
                    && preferences.getBoolean(SettingsActivity.SHOW_CHART_NAME, true) ? View.VISIBLE : View.GONE);
        }
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void startPlayback() {
        if (!ready || playing || player == null) return;
        if (getSystemService(KeyguardManager.class).isKeyguardLocked()) return;
        Rect screen = screenBounds();
        if (screen.width() < screen.height()) {
            showMessage("请先把游戏切到横屏");
            return;
        }
        long anchor = SystemClock.uptimeMillis();
        boolean startManual = !selfTest && preferences.getBoolean(SettingsActivity.START_MANUAL, false);
        try {
            if (!player.start(anchor, screen.width(), screen.height(), getPackageName(), selfTest, startManual,
                    showTouchMarkers())) {
                String error = player.getError();
                if (!TextUtils.isEmpty(error)) showMessage(error);
                return;
            }
            playing = true;
            manual = startManual;
            updateTouchMarkerWindow();
            updatePanel();
            updateNotification();
            main.postDelayed(playbackCheck, 130);
        } catch (Exception e) {
            showMessage("无法开始播放");
            stopPlayback();
        }
    }

    private Rect screenBounds() {
        return PlaybackViewport.screenBounds(windows);
    }

    private void toggleManual() {
        if (!playing || player == null) return;
        try {
            if (player.setManual(!manual)) {
                manual = !manual;
                updateTouchMarkerWindow();
                updatePanel();
            } else {
                checkPlayback();
            }
        } catch (Exception e) {
            showMessage("无法切换演奏方式");
            stopPlayback();
        }
    }

    private void checkPlayback() {
        if (!playing || closed || player == null) return;
        try {
            if (player.isPlaying()) {
                main.postDelayed(playbackCheck, 130);
                return;
            }
            String error = player.getError();
            if (error != null && !error.isEmpty()) showMessage(error);
        } catch (Exception e) {
            showMessage("触摸服务已断开");
        }
        playing = false;
        manual = false;
        updateTouchMarkerWindow();
        updatePanel();
        updateNotification();
    }

    private void stopPlayback() {
        main.removeCallbacks(playbackCheck);
        if (player != null) {
            try { player.stop(); } catch (Exception e) { android.util.Log.w("PhigrosAutoplay", "Cannot stop playback", e); }
        }
        boolean wasPlaying = playing;
        playing = false;
        manual = false;
        updateTouchMarkerWindow();
        if (wasPlaying && !closed) {
            updatePanel();
            updateNotification();
        }
    }

    private boolean showTouchMarkers() {
        return preferences.getBoolean(SettingsActivity.SHOW_TOUCH_MARKERS, false)
                && preferences.getInt(MarkerStyle.OPACITY, MarkerStyle.DEFAULT_OPACITY) > 0;
    }

    private void updateTouchMarkerPreference() {
        if (playing && player != null) {
            try {
                player.setTouchMarkersEnabled(showTouchMarkers());
            } catch (RemoteException e) {
                android.util.Log.w("PhigrosAutoplay", "Cannot update touch marker setting", e);
            }
        }
        updateTouchMarkerWindow();
    }

    private void updateTouchMarkerWindow() {
        if (closed || !playing || manual || player == null || !showTouchMarkers()) {
            if (touchMarkerView != null) {
                windows.removeViewImmediate(touchMarkerView);
                touchMarkerView = null;
            }
            return;
        }
        MarkerStyle style = MarkerStyle.read(preferences);
        float alpha = style.windowAlpha(this);
        if (touchMarkerView != null) {
            touchMarkerView.setRadius(style.radius());
            WindowManager.LayoutParams layout = (WindowManager.LayoutParams) touchMarkerView.getLayoutParams();
            if (layout.alpha != alpha) {
                layout.alpha = alpha;
                windows.updateViewLayout(touchMarkerView, layout);
            }
            return;
        }

        WindowManager.LayoutParams markerLayout = new WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT);
        markerLayout.gravity = Gravity.TOP | Gravity.LEFT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            markerLayout.setFitInsetsTypes(0);
            markerLayout.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
        } else {
            markerLayout.flags |= WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS;
            markerLayout.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_SHORT_EDGES;
        }
        // Android 12 起会检查悬浮窗的窗口透明度，逐像素透明不能代替这一设置。
        markerLayout.alpha = alpha;
        TouchMarkerView view = new TouchMarkerView(this, player, style.radius());
        try {
            windows.addView(view, markerLayout);
            touchMarkerView = view;
        } catch (RuntimeException e) {
            android.util.Log.w("PhigrosAutoplay", "Cannot show touch marker window", e);
        }
    }

    private void hideOverlay() {
        if (panel != null) {
            windows.removeViewImmediate(panel);
            panel = null;
        }
    }

    @Override
    public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        if (playing && config.orientation == Configuration.ORIENTATION_PORTRAIT) stopPlayback();
    }

    private void makeChannel() {
        getSystemService(NotificationManager.class).createNotificationChannel(
                new NotificationChannel(CHANNEL, "谱面播放", NotificationManager.IMPORTANCE_LOW));
    }

    private Notification notification() {
        Intent activity = new Intent(this, MainActivity.class)
                .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        PendingIntent open = PendingIntent.getActivity(this, 1, activity, PendingIntent.FLAG_IMMUTABLE);
        Notification.Builder builder = new Notification.Builder(this, CHANNEL)
                .setContentTitle("点击打开Phigros Autoplay")
                .setContentText(playing ? "正在播放谱面" : "悬浮开始按钮已开启")
                .setSmallIcon(android.R.drawable.ic_media_play)
                .setContentIntent(open)
                .setOngoing(true);
        if (Build.VERSION.SDK_INT >= 31) builder.setForegroundServiceBehavior(Notification.FOREGROUND_SERVICE_IMMEDIATE);
        return builder.build();
    }

    private void updateNotification() {
        getSystemService(NotificationManager.class).notify(NOTIFICATION, notification());
    }

    private void showMessage(String text) {
        Toast.makeText(this, text, Toast.LENGTH_LONG).show();
    }

    @Override public IBinder onBind(Intent intent) { return null; }

    @Override
    public void onDestroy() {
        closed = true;
        unregisterReceiver(screenOff);
        preferences.unregisterOnSharedPreferenceChangeListener(preferencesChanged);
        armedPlanPath = null;
        main.removeCallbacksAndMessages(null);
        stopPlayback();
        hideOverlay();
        if (bound) {
            try { Shizuku.unbindUserService(serviceArgs, connection, true); } catch (RuntimeException ignored) { }
        }
        background.shutdownNow();
        stopForeground(STOP_FOREGROUND_REMOVE);
        super.onDestroy();
    }

    private final class ControlPanel extends LinearLayout {
        private final int slop = ViewConfiguration.get(getContext()).getScaledTouchSlop();
        private float downX, downY;
        private int initialX, initialY;
        private boolean dragging;

        private ControlPanel() {
            super(OverlayService.this);
        }

        @Override
        public boolean dispatchTouchEvent(MotionEvent event) {
            // 系统分发的注入触摸不能触发开始、停止或拖动。
            if (event.getDeviceId() == KeyCharacterMap.VIRTUAL_KEYBOARD) return true;
            return super.dispatchTouchEvent(event);
        }

        @Override
        public boolean onInterceptTouchEvent(MotionEvent event) {
            if (event.getActionMasked() == MotionEvent.ACTION_DOWN) {
                dragging = false;
                downX = event.getRawX();
                downY = event.getRawY();
                initialX = layout.x;
                initialY = layout.y;
            } else if (event.getActionMasked() == MotionEvent.ACTION_MOVE &&
                    (Math.abs(event.getRawX() - downX) > slop || Math.abs(event.getRawY() - downY) > slop)) {
                dragging = true;
                movePanel(event);
                return true;
            }
            return false;
        }

        @Override
        public boolean onTouchEvent(MotionEvent event) {
            if (!dragging) return false;
            if (event.getActionMasked() == MotionEvent.ACTION_MOVE) movePanel(event);
            if (event.getActionMasked() == MotionEvent.ACTION_UP || event.getActionMasked() == MotionEvent.ACTION_CANCEL) {
                dragging = false;
            }
            return true;
        }

        private void movePanel(MotionEvent event) {
            Rect screen = screenBounds();
            int limitX = Math.max(0, screen.width() - getWidth());
            int limitY = Math.max(0, screen.height() - getHeight());
            layout.x = Math.max(0, Math.min(limitX, initialX - Math.round(event.getRawX() - downX)));
            layout.y = Math.max(0, Math.min(limitY, initialY + Math.round(event.getRawY() - downY)));
            windows.updateViewLayout(this, layout);
        }
    }
}
