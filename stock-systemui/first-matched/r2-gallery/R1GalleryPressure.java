package org.opensmartisanos.gallery.r2;

import android.content.Context;
import android.hardware.display.DisplayManager;
import android.os.Build;
import android.provider.Settings;
import android.view.Display;

/** R1's pressure admission and cached threshold at the Android 15 API boundary. */
public final class R1GalleryPressure {
    private static float threshold = -1f;

    private R1GalleryPressure() {}

    public static boolean isPressed(Context context, float pressure) {
        if (threshold < 0f) {
            threshold = Settings.Global.getFloat(
                    context.getContentResolver(), "pressure_of_forcetouch", 0.6f);
        }
        if (!(pressure >= threshold) || !"trident".equalsIgnoreCase(Build.DEVICE)) {
            return false;
        }
        Display display;
        try {
            display = context.getDisplay();
        } catch (UnsupportedOperationException e) {
            DisplayManager manager = context.getSystemService(DisplayManager.class);
            display = manager == null ? null : manager.getDisplay(Display.DEFAULT_DISPLAY);
        }
        return display != null && display.getDisplayId() == Display.DEFAULT_DISPLAY;
    }
}
