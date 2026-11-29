package com.android.gallery3d.photoeditor;

import android.content.ClipData;
import android.content.Context;
import android.content.Intent;
import android.graphics.BitmapFactory;
import android.net.Uri;
import android.util.Log;
import android.webkit.MimeTypeMap;

import androidx.core.content.FileProvider;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.StandardCopyOption;
import java.util.Collections;
import java.util.List;

/** Grants the selected share target read access through Gallery's stock FileProvider. */
public final class StockPhotoEditorShare {
    private static final String AUTHORITY = "com.android.gallery3d.files";

    private StockPhotoEditorShare() {}

    static boolean attach(Context context, Intent intent, Uri source) {
        if (source == null) {
            return false;
        }
        final Uri shared = "file".equals(source.getScheme()) ? fromFile(context, source) : source;
        if (shared == null) {
            return false;
        }
        intent.putExtra(Intent.EXTRA_STREAM, shared);
        if ("content".equals(shared.getScheme())) {
            intent.setClipData(ClipData.newRawUri(null, shared));
            intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        }
        return true;
    }

    @SuppressWarnings("deprecation")
    public static boolean attachMedia(Intent intent) {
        List<Uri> items = Intent.ACTION_SEND_MULTIPLE.equals(intent.getAction())
                ? intent.getParcelableArrayListExtra(Intent.EXTRA_STREAM)
                : Collections.singletonList(intent.getParcelableExtra(Intent.EXTRA_STREAM));
        if (items == null || items.isEmpty()) {
            return false;
        }
        ClipData data = null;
        for (Uri uri : items) {
            if (uri == null || !"content".equals(uri.getScheme())) {
                return false;
            }
            if (data == null) {
                data = ClipData.newRawUri(null, uri);
            } else {
                data.addItem(new ClipData.Item(uri));
            }
        }
        intent.setClipData(data);
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        return true;
    }

    private static Uri fromFile(Context context, Uri source) {
        final String path = source.getPath();
        if (path == null) {
            return null;
        }
        final File file = new File(path);
        try {
            return FileProvider.getUriForFile(context, AUTHORITY, file);
        } catch (IllegalArgumentException outsideProviderRoots) {
            // The editor's stock private tempSource is outside the existing provider roots.
            return copyEditorResult(context, file);
        }
    }

    private static Uri copyEditorResult(Context context, File source) {
        File copy = null;
        try {
            final File editorResult = new File(context.getFilesDir(), "tempSource");
            final File externalCache = context.getExternalCacheDir();
            if (externalCache == null
                    || !source.getCanonicalFile().equals(editorResult.getCanonicalFile())) {
                return null;
            }
            final BitmapFactory.Options image = new BitmapFactory.Options();
            image.inJustDecodeBounds = true;
            BitmapFactory.decodeFile(editorResult.getPath(), image);
            final String extension = image.outMimeType == null ? null
                    : MimeTypeMap.getSingleton().getExtensionFromMimeType(image.outMimeType);
            if (extension == null) {
                return null;
            }
            final File directory = new File(externalCache, ".SharedAlbum/PhotoEditor");
            if (!directory.isDirectory() && !directory.mkdirs() && !directory.isDirectory()) {
                return null;
            }
            copy = File.createTempFile("edited-", "." + extension, directory);
            Files.copy(editorResult.toPath(), copy.toPath(), StandardCopyOption.REPLACE_EXISTING);
            return FileProvider.getUriForFile(context, AUTHORITY, copy);
        } catch (IOException | IllegalArgumentException e) {
            if (copy != null) {
                copy.delete();
            }
            Log.w("PhotoEditor2", "Could not prepare the edited photo for sharing", e);
            return null;
        }
    }
}
