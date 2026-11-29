package com.android.gallery3d.photoeditor.view;

import android.util.Log;
import android.view.GestureDetector;

import java.lang.reflect.Field;

/** Keeps the stock doodle threshold on the platform's own gesture recognizer. */
public final class StockEditorGestures {
    private StockEditorGestures() {}

    public static void setDoodleTouchSlop(GestureDetector detector, int pixels) {
        try {
            // Android 15 retains this field as an unsupported non-SDK interface.
            Field touchSlop = GestureDetector.class.getDeclaredField("mTouchSlopSquare");
            touchSlop.setAccessible(true);
            touchSlop.setInt(detector, pixels * pixels);
        } catch (ReflectiveOperationException | SecurityException e) {
            Log.w("StockEditorGestures", "Using the platform default touch slop", e);
        }
    }
}
