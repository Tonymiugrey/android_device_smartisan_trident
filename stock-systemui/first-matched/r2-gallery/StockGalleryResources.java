package org.opensmartisanos.gallery.r2;

import android.content.Context;
import android.content.res.Resources;
import android.content.res.loader.ResourcesLoader;
import android.content.res.loader.ResourcesProvider;
import android.os.ParcelFileDescriptor;

import java.io.File;
import java.io.IOException;

/** Loads the original R2 package 0x02 before Gallery creates its providers. */
public final class StockGalleryResources {
    private static final File STOCK_APK =
            new File("/system/etc/smartisan-ui/r2-framework-smartisanos-res.apk");

    private StockGalleryResources() {}

    public static void install(Context context) {
        Resources resources = context.getResources();
        ResourcesLoader loader = new ResourcesLoader();
        try (ParcelFileDescriptor fd = ParcelFileDescriptor.open(
                STOCK_APK, ParcelFileDescriptor.MODE_READ_ONLY)) {
            loader.addProvider(ResourcesProvider.loadFromApk(fd));
        } catch (IOException e) {
            throw new IllegalStateException("Cannot load the R2 Gallery framework resources", e);
        }
        resources.addLoaders(loader);
        if (!"smartisanos:layout/smartisan_progress_dialog".equals(
                resources.getResourceName(0x02060086))) {
            throw new IllegalStateException("The R2 Gallery framework resource IDs changed");
        }
    }
}
