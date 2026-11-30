package com.android.systemui.screenshot.r1port;
import android.content.Context;
import android.os.SystemProperties;
import android.window.DesktopModeFlags;
public final class NativePolicy {
  public static boolean canEnterDesktopMode(Context c) {
    return (!SystemProperties.getBoolean("persist.wm.debug.desktop_mode_enforce_device_restrictions",true)
      || c.getResources().getBoolean(com.android.internal.R.bool.config_isDesktopModeSupported))
      && DesktopModeFlags.ENABLE_DESKTOP_WINDOWING_MODE.isTrue();
  }
}
