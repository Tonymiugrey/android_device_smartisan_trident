package com.smartisan.gallery.util;

import android.content.Context;
import android.os.Environment;
import android.os.storage.StorageManager;
import android.os.storage.StorageVolume;

import java.io.File;

/** Resolve the original removable-storage path through the Android volume service. */
public final class StockGalleryStorage {
    private StockGalleryStorage() {}

    public static String removablePath(Context context) {
        if (context == null) return "";

        StorageManager storage = context.getSystemService(StorageManager.class);
        if (storage == null) return "";

        for (StorageVolume volume : storage.getStorageVolumes()) {
            if (!volume.isRemovable() || volume.isPrimary() || volume.isEmulated()
                    || !Environment.MEDIA_MOUNTED.equals(volume.getState())) continue;
            File directory = volume.getDirectory();
            if (directory != null) return directory.getPath();
        }
        return "";
    }
}
