package com.smartisanos.screenrecorder.a15;

import android.app.Activity;
import android.app.KeyguardManager;
import android.app.Notification;
import android.app.Service;
import android.Manifest;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ServiceInfo;
import android.graphics.Rect;
import android.hardware.display.DisplayManager;
import android.hardware.display.VirtualDisplay;
import android.media.projection.MediaProjection;
import android.media.projection.MediaProjectionManager;
import android.os.Handler;
import android.os.Looper;
import android.os.UserManager;
import android.view.Display;
import android.view.Surface;

import com.smartisanos.screenrecorder.SettingConstant;
import com.smartisanos.screenrecorder.utils.DatabaseUtils;

/**
 * Native Android 15 phone-only grant, foreground and encoder attachment.
 * Instantiate where the private typed foreground service owns the request.
 * Not an exported endpoint, window presenter, crop implementation or encoder.
 */
public final class DarwinPhoneProjection {
    private static final int RECORD_AUDIO_REQUEST = 8403;

    public interface Owner {
        /** Same service, App and countdown generation; revocation must invalidate it. */
        boolean stillCurrent();
        void ended(DarwinPhoneProjection owned);
        void capturedContentSize(DarwinPhoneProjection owned, int width, int height);
    }

    private final Service service;
    private final Handler main;
    private final int notificationId;
    private Session active;
    private boolean notifyingEnd;

    public DarwinPhoneProjection(Service service, Handler main, int notificationId) {
        if (service == null || main == null || main.getLooper() != Looper.getMainLooper()
                || notificationId <= 0) throw new IllegalArgumentException();
        this.service = service;
        this.main = main;
        this.notificationId = notificationId;
    }

    /** Requests a system ScreenCast session from the private foreground recording activity. */
    public static Intent request(Activity visible) {
        onMain();
        if (visible == null || visible.isFinishing() || !userReady(visible, true)) return null;
        Display display = visible.getDisplay();
        if (display == null || display.getDisplayId() != Display.DEFAULT_DISPLAY) return null;
        MediaProjectionManager manager = visible.getSystemService(MediaProjectionManager.class);
        if (manager == null) return null;
        final boolean showTouches = DatabaseUtils.getInstance(visible).getValueFromDB(
                "key_touch_assistant_status", 0) == 1;
        return manager.createSmartisanRecorderResult(visible, showTouches);
    }

    public static boolean requestMissingAudioPermission(Activity activity) {
        if (soundMode(activity) == SettingConstant.RECORD_SOUND_NONE || hasAudioPermission(activity)) {
            return false;
        }
        activity.requestPermissions(new String[]{Manifest.permission.RECORD_AUDIO}, RECORD_AUDIO_REQUEST);
        return true;
    }

    public static boolean isAudioPermissionResult(int requestCode) {
        return requestCode == RECORD_AUDIO_REQUEST;
    }

    private static boolean hasAudioPermission(Context context) {
        return context.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                == PackageManager.PERMISSION_GRANTED;
    }

    private static int soundMode(Context context) {
        int selected = DatabaseUtils.getInstance(context).getValueFromDB(
                "screen_record_sound_settings", SettingConstant.RECORD_SOUND_NONE);
        return selected == SettingConstant.RECORD_SOUND_MIC || selected == SettingConstant.RECORD_SOUND_MEDIA
                ? selected : SettingConstant.RECORD_SOUND_NONE;
    }

    /**
     * Begin only for the native Activity result already matched to the one private owner.
     * The caller must take the result from one start operation and clear it immediately.
     */
    public boolean begin(Owner owner, int result, Intent consent, Notification notification) {
        onMain();
        if (active != null || notifyingEnd || owner == null || result != Activity.RESULT_OK
                || consent == null || notification == null || !userReady(service, true)
                || !live(owner)) return false;
        Session session = new Session(owner);
        active = session;
        try {
            MediaProjectionManager manager = service.getSystemService(MediaProjectionManager.class);
            if (manager == null) throw new IllegalStateException();
            session.sound = soundMode(service);
            final boolean audioRevoked = session.sound != SettingConstant.RECORD_SOUND_NONE
                    && !hasAudioPermission(service);
            int types = ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION;
            if (session.sound == SettingConstant.RECORD_SOUND_MIC && !audioRevoked) {
                types |= ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE;
            }
            service.startForeground(notificationId, notification, types);
            if (active != session) {
                if (active == null) cleanup(() -> service.stopForeground(Service.STOP_FOREGROUND_REMOVE));
                return false;
            }
            session.foreground = true;
            if (audioRevoked) {
                close(session, false);
                return false;
            }
            // Native getMediaProjection itself enforces the genuine one-time result.
            MediaProjection granted = manager.getMediaProjection(result, consent);
            if (active != session) {
                if (granted != null) cleanup(granted::stop);
                return false;
            }
            session.projection = granted;
            if (granted == null || !live(owner) || !userReady(service, true))
                throw new IllegalStateException();
            granted.registerCallback(session.callback, main);
            if (active != session) {
                cleanup(() -> granted.unregisterCallback(session.callback));
                return false;
            }
            session.callbackRegistered = true;
            return true;
        } catch (RuntimeException rejected) {
            close(session, false);
            return false;
        }
    }

    /** Exact local owner sends the original VideoEncoder input Surface; caller owns the Surface. */
    public boolean attach(Owner owner, Object encoder, Display display, Rect rectangle,
            Surface encoderSurface, int width, int height, int dpi) {
        onMain();
        Session session = active;
        if (session == null || session.owner != owner || session.attaching
                || session.attempted || session.projection == null || !session.callbackRegistered
                || encoder == null || display == null || display.getDisplayId() != Display.DEFAULT_DISPLAY
                || rectangle != null || encoderSurface == null || !encoderSurface.isValid()
                || width <= 0 || height <= 0 || dpi <= 0 || !userReady(service, true) || !live(owner)) {
            return false;
        }
        session.attempted = true; // The OS may consume its one-use receipt even when it throws.
        session.attaching = true;
        session.encoder = encoder;
        try {
            if (session.sound != SettingConstant.RECORD_SOUND_NONE
                    && (!(encoder instanceof DarwinPhoneEncoder)
                    || !((DarwinPhoneEncoder) encoder).startAudio(session.projection,
                            session.sound == SettingConstant.RECORD_SOUND_MIC))) {
                close(session, false);
                return false;
            }
            VirtualDisplay displayForConsent = session.projection.createVirtualDisplay(
                    "Smartisan ScreenRecorder", width, height, dpi,
                    DisplayManager.VIRTUAL_DISPLAY_FLAG_AUTO_MIRROR, encoderSurface, null, main);
            if (active != session) {
                if (displayForConsent != null) cleanup(displayForConsent::release);
                return false;
            }
            session.display = displayForConsent;
            if (displayForConsent == null || !live(owner) || !userReady(service, true)) {
                close(session, false);
                return false;
            }
            return true;
        } catch (RuntimeException denied) {
            close(session, false);
            return false;
        } finally {
            session.attaching = false;
        }
    }

    /** Idle stop or private service destroy. Repeated/stale requests are no-ops. */
    public void stop(Owner sender) {
        onMain();
        Session session = active;
        if (session != null && sender != null && sender == session.owner) close(session, false);
    }

    /** Called from old encoder completion via the same main Handler, never with a reused token. */
    public void encoderFinished(Owner sender, Object encoder) {
        onMain();
        Session session = active;
        if (session != null && sender == session.owner && encoder != null
                && encoder == session.encoder) close(session, false);
    }

    private void close(Session session, boolean nativeAlreadyStopped) {
        if (session == null || active != session) return;
        active = null; // Invalidate old owner and Binder callbacks before any release can reenter.
        notifyingEnd = true;
        try {
            if (session.display != null) cleanup(session.display::release);
            if (session.projection != null) {
                if (session.callbackRegistered)
                    cleanup(() -> session.projection.unregisterCallback(session.callback));
                if (!nativeAlreadyStopped) cleanup(session.projection::stop);
            }
            if (session.foreground)
                cleanup(() -> service.stopForeground(Service.STOP_FOREGROUND_REMOVE));
        } finally {
            try { cleanup(() -> session.owner.ended(this)); }
            finally { notifyingEnd = false; }
        }
    }

    private static void cleanup(Runnable work) {
        try { work.run(); } catch (RuntimeException denied) {
            // Retire independently, never let failure on one native handle leak another.
        }
    }

    private static boolean live(Owner owner) {
        try { return owner.stillCurrent(); } catch (RuntimeException unavailable) { return false; }
    }

    private static boolean userReady(Context context, boolean requireScreen) {
        try {
            UserManager user = context.getSystemService(UserManager.class);
            KeyguardManager lock = context.getSystemService(KeyguardManager.class);
            return user != null && user.isUserUnlocked() && user.isUserForeground()
                    && lock != null && !lock.isDeviceLocked()
                    && (!requireScreen || !lock.isKeyguardLocked());
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    private static void onMain() {
        if (Looper.myLooper() != Looper.getMainLooper()) throw new IllegalStateException();
    }

    private final class Session {
        final Owner owner;
        int sound;
        boolean foreground, callbackRegistered, attaching, attempted;
        Object encoder;
        MediaProjection projection;
        VirtualDisplay display;
        Session(Owner owner) { this.owner = owner; }
        final MediaProjection.Callback callback = new MediaProjection.Callback() {
            @Override public void onStop() {
                if (active == Session.this) close(Session.this, true);
            }
            @Override public void onCapturedContentResize(int width, int height) {
                if (active != Session.this || display == null || !live(owner)
                        || !userReady(service, true) || width <= 0 || height <= 0) return;
                cleanup(() -> owner.capturedContentSize(DarwinPhoneProjection.this, width, height));
            }
        };
    }
}
