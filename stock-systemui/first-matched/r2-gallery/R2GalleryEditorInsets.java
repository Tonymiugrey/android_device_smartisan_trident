package org.opensmartisanos.gallery.r2;

import android.app.Activity;
import android.content.res.Configuration;
import android.graphics.Insets;
import android.view.View;
import android.view.WindowInsets;

/** Fits the stock editor to Android's bars while its own navigation slot reserves the bottom. */
public final class R2GalleryEditorInsets {
    private R2GalleryEditorInsets() {}

    public static void install(Activity activity) {
        View content = activity.requireViewById(android.R.id.content);
        View navigationSlot = activity.findViewById(0x7f0901a4);
        content.setOnApplyWindowInsetsListener((view, insets) -> {
            Insets navigation = insets.getInsets(WindowInsets.Type.navigationBars());
            Insets safeArea = insets.getInsetsIgnoringVisibility(
                    WindowInsets.Type.statusBars() | WindowInsets.Type.displayCutout());
            boolean portrait = view.getResources().getConfiguration().orientation
                    == Configuration.ORIENTATION_PORTRAIT;
            int top = portrait ? safeArea.top : 0;
            int left = Math.max(navigation.left, safeArea.left);
            int right = Math.max(navigation.right, safeArea.right);
            view.setPadding(left, top, right, 0);
            if (navigationSlot != null) {
                navigationSlot.requestLayout();
            }
            return insets.inset(left, top, right, 0);
        });
        content.requestApplyInsets();
    }

    public static int navigationHeight(View view) {
        WindowInsets insets = view.getRootWindowInsets();
        return insets == null ? 0 : insets.getInsets(WindowInsets.Type.navigationBars()).bottom;
    }
}
