// SPDX-License-Identifier: Apache-2.0
package com.smartisanos.screenrecorder.a15;

import android.content.Context;
import android.content.res.Resources;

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
}
