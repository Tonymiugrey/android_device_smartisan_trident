package com.android.systemui.screenshot.r1port;

import android.app.Service;
import android.os.Build;
import android.os.Message;
import android.os.Messenger;
import android.os.RemoteException;
import android.os.SystemProperties;
import android.view.WindowManager;
import com.android.internal.util.ScreenshotRequest;

/** Internal owner invoked from existing SystemUI Messenger after original UID check. */
public final class SosCropRouter {
    private SosService crop;
    public boolean route(Service owner, Message m, boolean standardBusy, boolean dead,
            Runnable closeOldPreview) {
        if (m.sendingUid != android.os.Process.SYSTEM_UID || m.replyTo == null) return true;
        if (!Build.DEVICE.equals("trident")
                || !SystemProperties.getBoolean("ro.sos.r1_screenshot_chord", false)) return false;
        if (m.arg2 == com.android.internal.util.R1ScreenshotOwnerProof.MARKER) {
            if (m.what != 0 || !(m.obj instanceof ScreenshotRequest)
                    || ((ScreenshotRequest)m.obj).getUserId() != owner.getUserId()
                    || ((ScreenshotRequest)m.obj).getUserId() < 0
                    || ((ScreenshotRequest)m.obj).getSource()
                            != WindowManager.ScreenshotSource.SCREENSHOT_KEY_CHORD
                    || com.android.internal.util.R1ScreenshotOwnerProof.read(m) == null) {
                fail(m.replyTo);
                return true;
            }
        }
        final boolean region = m.what == 0 && m.obj instanceof ScreenshotRequest
                && ((ScreenshotRequest)m.obj).getType() == WindowManager.TAKE_SCREENSHOT_SELECTED_REGION
                && ((ScreenshotRequest)m.obj).getSource()
                        == WindowManager.ScreenshotSource.SCREENSHOT_KEY_CHORD
                && com.android.internal.util.R1ScreenshotOwnerProof.read(m)!=null;
        if (!region && (crop == null || !crop.busy())) return false;
        if (!region || standardBusy || dead) { fail(m.replyTo); return true; }
        try {
            if (crop == null) crop = SosService.region(owner);
            if (!crop.busy()) closeOldPreview.run();
            return crop.handle(m);
        } catch (RuntimeException | LinkageError e) {
            fail(m.replyTo);
            return true;
        }
    }
    private static void fail(Messenger m) {
        try { m.send(Message.obtain(null,1,null)); m.send(Message.obtain(null,2,null)); }
        catch (RemoteException ignored) {}
    }
    public void abort() { if (crop != null) crop.unbind(); }
    public void close() { if (crop != null) { crop.destroy(); crop = null; } }
}
