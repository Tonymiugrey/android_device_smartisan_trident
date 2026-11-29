package com.android.gallery3d.photoeditor.view;

import android.content.Context;
import android.util.Log;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.util.Comparator;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** Loads the stock filter catalog and materializes bundles for the native editor. */
public final class StockEditorFilters {
    private static final String TAG = "StockEditorFilters";
    private static final String ASSETS = "stock_filters/";
    private static final String CACHE = "stock-filters-1624531331877";

    private StockEditorFilters() {}

    public static String catalog(Context context) {
        try (InputStream input = context.getAssets().open(ASSETS + "catalog.json");
                ByteArrayOutputStream output = new ByteArrayOutputStream()) {
            input.transferTo(output);
            return new String(output.toByteArray(), StandardCharsets.UTF_8);
        } catch (IOException e) {
            Log.w(TAG, "Could not read the bundled filter catalog", e);
            return "[]";
        }
    }

    public static synchronized String prepare(Context context, String id) {
        if (id == null || !id.matches("[0-9]+")) {
            return null;
        }
        Path root = context.getCacheDir().toPath().resolve(CACHE);
        Path target = root.resolve(id);
        if (Files.isDirectory(target)) {
            return target.toString();
        }
        Path staging = null;
        try {
            Files.createDirectories(root);
            staging = Files.createTempDirectory(root, id + "-");
            try (ZipInputStream zip = new ZipInputStream(
                    context.getAssets().open(ASSETS + "bundles/" + id + ".zip"))) {
                ZipEntry entry;
                while ((entry = zip.getNextEntry()) != null) {
                    Path destination = staging.resolve(entry.getName()).normalize();
                    if (!destination.startsWith(staging) || destination.equals(staging)) {
                        throw new IOException("Invalid filter entry");
                    }
                    if (entry.isDirectory()) {
                        Files.createDirectories(destination);
                    } else {
                        Files.createDirectories(destination.getParent());
                        Files.copy(zip, destination);
                    }
                    zip.closeEntry();
                }
            }
            if (!Files.isRegularFile(staging.resolve("config.json"))) {
                throw new IOException("Missing stock filter configuration");
            }
            Files.move(staging, target, StandardCopyOption.ATOMIC_MOVE);
            return target.toString();
        } catch (IOException e) {
            if (Files.isDirectory(target)) {
                return target.toString();
            }
            Log.w(TAG, "Could not unpack filter " + id, e);
            return null;
        } finally {
            if (staging != null && Files.exists(staging)) {
                try (Stream<Path> paths = Files.walk(staging)) {
                    for (Path path : paths.sorted(Comparator.reverseOrder()).collect(Collectors.toList())) {
                        Files.deleteIfExists(path);
                    }
                } catch (IOException e) {
                    Log.w(TAG, "Could not clean up an incomplete bundle", e);
                }
            }
        }
    }
}
