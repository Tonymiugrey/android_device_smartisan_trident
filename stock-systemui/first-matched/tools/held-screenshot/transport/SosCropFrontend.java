package com.android.systemui.screenshot.r1port;

import android.content.Context;
import android.graphics.Bitmap;
import android.hardware.display.DisplayManager;
import android.view.Display;
import android.view.WindowInsets;
import android.view.View;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.WindowManager;
import com.android.internal.util.ScreenshotRequest;

/** Narrow compatibility seam: reuse OEM crop layout, drag handles, renderer and save button. */
public final class SosCropFrontend implements SosFrontend {
    private Object activeUi;
    private SosCropConfirm guard;
    public static void bind(android.widget.Button b, Runnable action) {
        b.setOnClickListener(v -> action.run());
    }
    public static void hide(android.widget.Button b) {
        if (b == null) return;
        b.setEnabled(false); b.setVisibility(android.view.View.GONE); b.setOnClickListener(null);
    }
    @Override public void show(SosCaptureSession s, ScreenshotRequest request, Runnable ready) throws Exception {
        if (activeUi != null || !s.mayShowInteractive()
                || request.getType() != WindowManager.TAKE_SCREENSHOT_SELECTED_REGION) {
            throw new IllegalStateException();
        }
        final Context owner = s.getOwnerContext();
        final Display d = owner.getSystemService(DisplayManager.class).getDisplay(s.getDisplayId());
        if (d == null || d.getDisplayId() != Display.DEFAULT_DISPLAY) throw new IllegalStateException();
        final Context wc = owner.createDisplayContext(d)
                .createWindowContext(WindowManager.LayoutParams.TYPE_SCREENSHOT, null);
        // GlobalScreenshot is package-private. The same-package public bridge invokes it.
        final Class<?> b = Class.forName("com.android.systemui.screenshot.R1CropSurface",
                true, owner.getClassLoader());
        final Object ui = b.getMethod("create", Context.class).invoke(null, wc);
        activeUi = ui;
        final View view = (View)b.getMethod("window", Object.class).invoke(null, ui);
        if (view == null) throw new IllegalStateException();
        final SosCropConfirm gate = new SosCropConfirm(
                () -> activeUi == ui && view.isAttachedToWindow() && view.isShown()
                        && view.isLaidOut() && s.mayShowInteractive());
        guard = gate;
        final WindowManager wm = wc.getSystemService(WindowManager.class);
        final boolean nav = wm.getCurrentWindowMetrics().getWindowInsets()
                .isVisible(WindowInsets.Type.navigationBars());
        final Runnable cancel = () -> { gate.cancel(); s.cancel(); };
        final Runnable confirm = () -> {
            if (!gate.confirm()) return;
            try {
                Bitmap crop = (Bitmap)b.getMethod("selected", Object.class).invoke(null, ui);
                if (crop == null || !s.mayShowInteractive()) { s.cancel(); return; }
                s.saveFinal(crop);
            } catch (ReflectiveOperationException | RuntimeException | LinkageError e) {
                s.cancel();
            }
        };
        b.getMethod("open", Object.class, SosCaptureSession.class, Runnable.class,
                Runnable.class, boolean.class).invoke(null, ui, s, confirm, cancel, nav);
        final Handler main = new Handler(Looper.getMainLooper());
        final long deadline = SystemClock.uptimeMillis() + 1000L;
        if (!main.post(new Runnable() {
            @Override public void run() {
                if (activeUi != ui) return;
                if (!s.mayShowInteractive() || SystemClock.uptimeMillis() >= deadline) {
                    cancel.run();
                    return;
                }
                if (!view.isAttachedToWindow() || !view.isShown() || !view.isLaidOut()) {
                    if (!main.postDelayed(this, 16L)) cancel.run();
                    return;
                }
                if (!gate.arm()) { cancel.run(); return; }
                ready.run();
            }
        })) throw new IllegalStateException();
    }
    @Override public void close() {
        final Object ui = activeUi;
        activeUi = null;
        if (guard != null) guard.cancel();
        guard = null;
        if (ui == null) return;
        try {
            final Class<?> b = Class.forName("com.android.systemui.screenshot.R1CropSurface",
                    true, ui.getClass().getClassLoader());
            b.getMethod("close", Object.class).invoke(null, ui);
        } catch (ReflectiveOperationException e) { throw new IllegalStateException(e); }
    }
}
