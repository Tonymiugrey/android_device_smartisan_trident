package com.android.systemui.screenshot.r1port;

import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Rect;
import android.os.AsyncTask;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.view.Display;
import android.view.WindowManager;
import android.view.WindowManagerGlobal;

import com.android.systemui.screenshot.scroll.R1A15ScrollClient;
import com.android.systemui.screenshot.scroll.R1ScrollPages;
import com.android.systemui.screenshot.scroll.R1ScrollTicket;

import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/** ScrollCapture handoff from the held screenshot's original menu to the private R1 compositor. */
final class SosHeldScroll implements R1ScrollPages.Guard {
    private static final String DONOR = "com.android.systemui.scrollscreenshot.ScrollScreenshot";
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final Executor WORKER = Executors.newSingleThreadExecutor();

    private final SosCaptureSession mSession;
    private final Context mChrome;
    private final int mRotation;
    private final AtomicBoolean mTerminalAction = new AtomicBoolean();
    private R1ScrollPages.Prepared mPrepared;
    private volatile R1ScrollPages mPages;
    private R1ScrollTicket mTicket;
    private volatile Object mEditorAnchor;
    private volatile boolean mClosed;

    static SosHeldScroll prepare(SosCaptureSession session, Display display) {
        if (!session.mayShowInteractive() || display.getDisplayId() != Display.DEFAULT_DISPLAY) {
            return null;
        }
        SosHeldScroll scroll = null;
        try {
            final Context chrome = session.getOwnerContext().createWindowContext(
                    display, WindowManager.LayoutParams.TYPE_SYSTEM_DIALOG, null);
            final Rect full = chrome.getSystemService(WindowManager.class)
                    .getMaximumWindowMetrics().getBounds();
            if (!full.equals(session.getOriginalBounds())) return null;
            scroll = new SosHeldScroll(session, chrome, display.getRotation());
            scroll.mPrepared = R1ScrollPages.prepare(scroll,
                    WindowManagerGlobal.getWindowManagerService());
            return scroll;
        } catch (Exception | LinkageError e) {
            if (scroll != null) scroll.close();
            return null;
        }
    }

    private SosHeldScroll(SosCaptureSession session, Context chrome, int rotation) {
        mSession = session;
        mChrome = chrome;
        mRotation = rotation;
    }

    boolean hasSupportedTarget() {
        return !mClosed && mPrepared.hasTarget();
    }

    void whenReady(Runnable callback) {
        mPrepared.whenReady(() -> MAIN.post(callback));
    }

    void start() {
        final long deadline = SystemClock.uptimeMillis() + 1000L;
        final Runnable awaitFocus = new Runnable() {
            @Override public void run() {
                if (!mayContinue() || SystemClock.uptimeMillis() >= deadline) {
                    mSession.cancel();
                } else if (mPrepared.available()) {
                    startAfterFocusRestored();
                } else if (!MAIN.postDelayed(this, 16L)) {
                    mSession.cancel();
                }
            }
        };
        if (!MAIN.post(awaitFocus)) mSession.cancel();
    }

    private void startAfterFocusRestored() {
        WORKER.execute(() -> {
            R1ScrollPages pages = null;
            try {
                final R1A15ScrollClient client = new R1A15ScrollClient(
                        WindowManagerGlobal.getWindowManagerService(),
                        AsyncTask.THREAD_POOL_EXECUTOR, mChrome);
                pages = mPrepared.start(client);
                final R1ScrollPages started = pages;
                if (!MAIN.post(() -> openDonor(started))) throw new IllegalStateException();
            } catch (Exception | LinkageError | OutOfMemoryError e) {
                if (pages != null) pages.close();
                MAIN.post(mSession::cancel);
            }
        });
    }

    private void openDonor(R1ScrollPages pages) {
        if (!mayContinue() || !pages.valid()) {
            pages.close();
            mSession.cancel();
            return;
        }
        mPages = pages;
        try {
            final Intent intent = new Intent().setClassName(mSession.getOwnerContext(), DONOR)
                    .putExtra("packageName", mSession.getTargetPackage())
                    .putExtra("appName", "")
                    .putExtra("screen_mode", false);
            mTicket = R1ScrollTicket.offer(intent, pages);
            if (mSession.getOwnerContext().startService(intent) == null) {
                throw new IllegalStateException();
            }
            MAIN.postDelayed(mTicket::close, 4000);
        } catch (RuntimeException | LinkageError e) {
            mSession.cancel();
        }
    }

    @Override public Context chromeContext() { return mChrome; }
    @Override public int displayId() { return mSession.getDisplayId(); }
    @Override public int ownerUserId() { return mSession.getOwner().getIdentifier(); }
    @Override public Rect originalBounds() { return mSession.getOriginalBounds(); }
    @Override public Bitmap originalBitmap() { return mSession.getBitmap(); }

    @Override public boolean mayContinue() {
        try {
            final Display display = mChrome.getDisplay();
            return !mClosed && mSession.mayShowInteractive() && display != null
                    && display.getDisplayId() == Display.DEFAULT_DISPLAY
                    && display.getState() == Display.STATE_ON
                    && display.getRotation() == mRotation;
        } catch (RuntimeException | LinkageError e) {
            return false;
        }
    }

    @Override public void attachLongUi(Object anchor) {
        if (!mayContinue() || anchor == null || mEditorAnchor != null) {
            throw new IllegalStateException();
        }
        mEditorAnchor = anchor;
    }

    @Override public boolean commitLongAction(int action, Bitmap pixels) {
        final R1ScrollPages pages = mPages;
        if (action < 0 || action > 2 || pages == null || !pages.commitValid()
                || !mTerminalAction.compareAndSet(false, true)) {
            return false;
        }
        if (action == 2) {
            boolean started = false;
            try {
                started = Looper.myLooper() == Looper.getMainLooper()
                        && SosHeldEditor.start(mEditorAnchor, mSession, pixels, true);
                if (started) {
                    // The broker owns a private copy; the app lease cannot follow editor focus.
                    pixels.recycle();
                    pages.abortCommit();
                }
                return started;
            } finally {
                if (!started) mTerminalAction.set(false);
            }
        }
        mSession.saveFinal(pixels, pages::commitValid, uri -> {
            try {
                if (action == 1 && mSession.mayShareCommitted(uri)) {
                    SosCommittedShare.show(mSession.getOwnerContext(), displayId(), uri,
                            mSession::mayShareCommitted);
                }
            } finally {
                pixels.recycle();
            }
        });
        return true;
    }

    @Override public void abandoned() {
        MAIN.post(() -> {
            if (!mTerminalAction.get()) mSession.cancel();
        });
    }

    void close() {
        mClosed = true;
        if (mEditorAnchor != null) EditorSessions.detach(mEditorAnchor);
        mEditorAnchor = null;
        if (mTicket != null) mTicket.close();
        if (mPages != null) {
            mPages.abortCommit();
            mPages.close();
        }
        if (mPrepared != null) mPrepared.close();
    }
}
