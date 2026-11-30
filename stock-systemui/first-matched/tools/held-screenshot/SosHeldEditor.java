package com.android.systemui.screenshot.r1port;

import android.content.Context;
import android.graphics.Bitmap;
import android.net.Uri;

/** Routes a selected screenshot to the existing same-user editor broker. */
final class SosHeldEditor implements EditorSessions.Owner {
    private final SosCaptureSession mSession;

    static boolean start(Object anchor, SosCaptureSession session, Bitmap selected, boolean longShot) {
        if (anchor == null || selected == null || selected.isRecycled()
                || !session.mayUseEditor()) return false;
        final SosHeldEditor owner = new SosHeldEditor(session);
        EditorSessions.attach(anchor, owner);
        boolean started = false;
        try {
            started = EditorSessions.start(anchor, selected, longShot);
            return started;
        } catch (RuntimeException | LinkageError e) {
            return false;
        } finally {
            if (!started) EditorSessions.detach(anchor);
        }
    }

    private SosHeldEditor(SosCaptureSession session) {
        mSession = session;
    }

    @Override public Context context() { return mSession.getOwnerContext(); }
    @Override public int displayId() { return mSession.getDisplayId(); }
    @Override public boolean mayContinue() { return mSession.mayUseEditor(); }
    @Override public boolean mayShareCommitted(Uri exact) {
        return mSession.mayShareCommitted(exact);
    }

    @Override public void edited(Bitmap rendered, boolean share) {
        mSession.saveFinal(rendered, uri -> {
            try {
                if (share && mayShareCommitted(uri)) {
                    SosCommittedShare.show(context(), displayId(), uri, this::mayShareCommitted);
                }
            } finally {
                rendered.recycle();
            }
        });
    }

    @Override public void cancelled() { mSession.cancel(); }
}
