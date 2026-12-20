package app.phigrosautoplay;

import android.os.ParcelFileDescriptor;

interface ITouchPlayer {
    void prepare(in ParcelFileDescriptor file) = 0;
    boolean start(long anchorTime, int width, int height, String appPackage, boolean selfTest,
                  boolean startManual, boolean showTouchMarkers) = 1;
    void stop() = 2;
    boolean isPlaying() = 3;
    String getError() = 4;
    boolean setManual(boolean enabled) = 5;
    void setTouchMarkersEnabled(boolean enabled) = 6;
    float[] getTouchMarkers() = 7;
    void destroy() = 16777114;
}
