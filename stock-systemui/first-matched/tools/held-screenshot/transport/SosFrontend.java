package com.android.systemui.screenshot.r1port;
import com.android.internal.util.ScreenshotRequest;
/** Private in-process seam for the original patched GlobalScreenshot, not a replacement UI.
 * Construct only after build verifies all OEM save/editor/share/long paths use this authority.
 * close must immediately detach all overlay(s), pending actions, editor and scroll sessions. */
public interface SosFrontend {
   void show(SosCaptureSession session,ScreenshotRequest request,Runnable ready) throws Exception;
   void close();
}
