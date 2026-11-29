// SPDX-License-Identifier: Apache-2.0
package com.smartisanos.screenrecorder.a15;

import android.app.Activity;
import android.content.Context;
import android.content.res.Resources;
import android.graphics.Insets;
import android.view.View;
import android.view.WindowInsets;

import org.opensmartisanos.gallery.r2.StockGalleryResources;

/** Attach R2 widget resources before the stock settings Activity creates its theme. */
public final class DarwinRecorderResources {
    private DarwinRecorderResources() {}

    public static void install(Context context) {
        try {
            if ("smartisanos".equals(context.getResources().getResourcePackageName(0x02060086))) {
                return;
            }
        } catch (Resources.NotFoundException absent) {
            // The platform has not attached the recorder's stock resources yet.
        }
        StockGalleryResources.install(context);
    }

    public static void insetStockSettings(Activity activity) {
        View content = activity.requireViewById(android.R.id.content);
        content.setOnApplyWindowInsetsListener((view, windowInsets) -> {
            Insets insets = windowInsets.getInsets(
                    WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout());
            view.setPadding(insets.left, insets.top, insets.right, insets.bottom);
            return windowInsets;
        });
        content.requestApplyInsets();
    }
}
