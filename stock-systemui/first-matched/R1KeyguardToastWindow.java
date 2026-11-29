package com.smartisanos.keyguard.widgets;

import android.app.Activity;
import android.content.Context;
import android.content.ContextWrapper;
import android.graphics.drawable.Drawable;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.util.TypedValue;
import android.view.Display;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.view.Window;
import android.view.WindowManager;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.lang.ref.WeakReference;

/** Attaches the original Toast window to its owning surface on Android 15. */
public final class R1KeyguardToastWindow implements View.OnAttachStateChangeListener,
        ViewTreeObserver.OnWindowFocusChangeListener {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static WeakReference<View> keyguard = new WeakReference<>(null);
    private static volatile R1KeyguardToastWindow active;
    private static volatile int keyguardEpoch;

    private final View root;
    private final View content;
    private final WindowManager manager;
    private final ViewTreeObserver observer;

    private R1KeyguardToastWindow(View root, View content, WindowManager manager) {
        this.root = root;
        this.content = content;
        this.manager = manager;
        observer = root.getViewTreeObserver();
    }

    public static void setKeyguardRoot(View root) {
        keyguard = new WeakReference<>(root);
    }

    public static int epoch() {
        return keyguardEpoch;
    }

    public static void onKeyguardHidden() {
        ++keyguardEpoch;
        if (Looper.myLooper() != Looper.getMainLooper()) {
            MAIN.post(R1KeyguardToastWindow::closeKeyguard);
        } else {
            closeKeyguard();
        }
    }

    private static void closeKeyguard() {
        R1KeyguardToastWindow current = active;
        if (current != null && current.root == keyguard.get()) current.close();
    }

    public static boolean isShowing() {
        return active != null;
    }

    public static int defaultYOffset(Context context) {
        return pixels(context, 92);
    }

    private static int pixels(Context context, int dp) {
        return Math.round(TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, dp,
                context.getResources().getDisplayMetrics()));
    }

    public static View makeContent(Context context, CharSequence message, Drawable background) {
        // R1 7.2.0.3 framework-res/res/layout/smartisan_transient_notification.xml.
        LinearLayout content = new LinearLayout(context);
        content.setOrientation(LinearLayout.VERTICAL);
        content.setBackground(background);
        TextView text = new TextView(context);
        text.setId(android.R.id.message);
        text.setText(message);
        text.setTextSize(13.5f);
        text.setTextColor(0xff996b3d);
        text.setGravity(Gravity.CENTER);
        LinearLayout.LayoutParams child = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.WRAP_CONTENT, ViewGroup.LayoutParams.WRAP_CONTENT, 1);
        child.gravity = Gravity.CENTER_HORIZONTAL;
        int horizontal = pixels(context, 18);
        int vertical = pixels(context, 10);
        child.setMargins(horizontal, vertical, horizontal, vertical);
        content.addView(text, child);
        return content;
    }

    private static Activity activityFor(Context context) {
        while (context instanceof ContextWrapper) {
            if (context instanceof Activity) return (Activity) context;
            context = ((ContextWrapper) context).getBaseContext();
        }
        return null;
    }

    public static int displayId(Context context) {
        Activity activity = activityFor(context);
        Display display = activity == null ? null : activity.getDisplay();
        return display == null ? Display.DEFAULT_DISPLAY : display.getDisplayId();
    }

    public static boolean present(View content, WindowManager.LayoutParams params, int epoch) {
        Activity activity = activityFor(content.getContext());
        Window window = activity == null ? null : activity.getWindow();
        if (activity == null && epoch != keyguardEpoch) return false;
        View root = window == null ? keyguard.get() : window.peekDecorView();
        if (root == null || !root.isAttachedToWindow() || !root.isShown()
                || !root.hasWindowFocus() || root.getWindowToken() == null) {
            return false;
        }
        PowerManager power = root.getContext().getSystemService(PowerManager.class);
        WindowManager manager = root.getContext().getSystemService(WindowManager.class);
        if (power == null || !power.isInteractive() || manager == null) return false;

        R1KeyguardToastWindow previous = active;
        if (previous != null) previous.close();
        params.type = WindowManager.LayoutParams.TYPE_APPLICATION_SUB_PANEL;
        params.token = root.getWindowToken();
        R1KeyguardToastWindow next = new R1KeyguardToastWindow(root, content, manager);
        try {
            manager.addView(content, params);
        } catch (WindowManager.BadTokenException | WindowManager.InvalidDisplayException e) {
            // The owner can disappear between resolving its token and adding the child.
            return false;
        }
        active = next;
        root.addOnAttachStateChangeListener(next);
        next.observer.addOnWindowFocusChangeListener(next);
        return true;
    }

    public static void remove(View content) {
        R1KeyguardToastWindow current = active;
        if (current != null && current.content == content) current.close();
    }

    private void close() {
        if (active != this) return;
        active = null;
        root.removeOnAttachStateChangeListener(this);
        if (observer.isAlive()) observer.removeOnWindowFocusChangeListener(this);
        if (content.getParent() != null) manager.removeViewImmediate(content);
    }

    @Override public void onViewAttachedToWindow(View view) {}
    @Override public void onViewDetachedFromWindow(View view) { close(); }
    @Override public void onWindowFocusChanged(boolean focused) { if (!focused) close(); }
}
