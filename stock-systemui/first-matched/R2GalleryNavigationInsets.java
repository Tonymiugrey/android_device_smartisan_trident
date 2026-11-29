package org.opensmartisanos.gallery.r2;

import android.app.Activity;
import android.graphics.Insets;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;

/** Replaces the legacy phone navigation flag with the remaining window insets. */
public final class R2GalleryNavigationInsets {
    private R2GalleryNavigationInsets() {}

    public static void install(Activity activity) {
        ViewGroup content = activity.findViewById(android.R.id.content);
        if (content == null || content.getChildCount() != 1
                || content.getChildAt(0).getFitsSystemWindows()) {
            return;
        }
        int left = content.getPaddingLeft();
        int top = content.getPaddingTop();
        int right = content.getPaddingRight();
        int bottom = content.getPaddingBottom();
        content.setOnApplyWindowInsetsListener((view, insets) -> {
            Insets navigation = insets.getInsets(WindowInsets.Type.navigationBars());
            view.setPadding(left + navigation.left, top, right + navigation.right,
                    bottom + navigation.bottom);
            return insets.inset(navigation.left, 0, navigation.right, navigation.bottom);
        });
        content.requestApplyInsets();
    }
}
