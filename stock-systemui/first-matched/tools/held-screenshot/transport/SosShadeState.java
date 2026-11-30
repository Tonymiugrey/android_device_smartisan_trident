package com.android.systemui.screenshot.r1port;

import android.app.Application;
import android.app.KeyguardManager;
import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.net.Uri;
import android.os.Binder;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemProperties;
import java.util.concurrent.FutureTask;
import java.util.concurrent.TimeUnit;

/** Main-process, same-UID, read-only. Unknown is not equivalent to a collapsed shade. */
public final class SosShadeState extends ContentProvider {
    static final Uri URI = Uri.parse("content://com.android.systemui.r1sos.shadestate");
    private static final String PKG = "com.android.systemui";
    private static final String APP = PKG + ".SystemUIApplication";
    private static final String STATUS_BAR = PKG + ".statusbar.phone.PhoneStatusBar";
    @Override public boolean onCreate() { return true; }

    @Override public Bundle call(String op, String arg, Bundle args) {
        if (Binder.getCallingUid() != android.os.Process.myUid()
                || !"get".equals(op) || arg != null || args != null) {
            throw new SecurityException("untrusted shade request");
        }
        if (!"trident".equals(Build.DEVICE)
                || !SystemProperties.getBoolean("ro.sos.r1_screenshot_chord", false)) {
            return Bundle.EMPTY;
        }
        final FutureTask<Boolean> read = new FutureTask<>(this::expanded);
        if (Looper.myLooper() == Looper.getMainLooper()) read.run();
        else if (!new Handler(Looper.getMainLooper()).post(read)) return Bundle.EMPTY;
        try {
            final boolean value = read.get(600, TimeUnit.MILLISECONDS);
            final Bundle result = new Bundle();
            result.putBoolean("expanded", value);
            return result;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        } catch (Exception | LinkageError denied) {
            // Caller must see indeterminate, not a collapsed shade.
        } finally {
            read.cancel(false);
        }
        return Bundle.EMPTY;
    }

    private boolean expanded() throws ReflectiveOperationException {
        final Context c = getContext();
        if (c == null || !PKG.equals(Application.getProcessName())) throw new IllegalStateException();
        final Context app = c.getApplicationContext();
        if (app == null || !PKG.equals(app.getPackageName()) || !APP.equals(app.getClass().getName())) {
            throw new IllegalStateException();
        }
        final KeyguardManager keyguard = app.getSystemService(KeyguardManager.class);
        if (keyguard == null || keyguard.isKeyguardLocked() || keyguard.isDeviceLocked()) {
            throw new IllegalStateException();
        }
        final Class<?> status = Class.forName(STATUS_BAR, false, app.getClassLoader());
        final Object owner = app.getClass().getMethod("getComponent", Class.class).invoke(app, status);
        if (owner == null || owner.getClass() != status) throw new IllegalStateException();
        return !(Boolean)status.getMethod("isPanelFullyCollapsed").invoke(owner);
    }

    @Override public Cursor query(Uri u, String[] p, String s, String[] a, String o) {
        throw new UnsupportedOperationException();
    }
    @Override public String getType(Uri u) { return null; }
    @Override public Uri insert(Uri u, ContentValues v) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri u, ContentValues v, String s, String[] a) {
        throw new UnsupportedOperationException();
    }
    @Override public int delete(Uri u, String s, String[] a) { throw new UnsupportedOperationException(); }
}
