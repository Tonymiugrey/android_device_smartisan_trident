package com.smartisanos.keyguard;

import android.app.ActivityManager;
import android.app.KeyguardManager;
import android.app.admin.DevicePolicyManager;
import android.content.Context;
import android.hardware.fingerprint.FingerprintManager;
import android.os.RemoteException;
import android.os.ServiceManager;
import com.android.internal.widget.ILockSettings;
import com.android.internal.widget.LockPatternUtils.StrongAuthTracker;

/** Checks A15 policy before the original keyguard consumes a fingerprint result. */
final class R1FingerprintPolicy {
    private final KeyguardManager keyguard;
    private final DevicePolicyManager devicePolicy;
    private final StrongAuthTracker strongAuth;

    R1FingerprintPolicy(Context context, StrongAuthTracker strongAuth) {
        keyguard = context.getSystemService(KeyguardManager.class);
        devicePolicy = context.getSystemService(DevicePolicyManager.class);
        this.strongAuth = strongAuth;
    }

    /** The caller provides the session owner and its registered A15 strong-auth tracker. */
    boolean accepts(int sessionUser, FingerprintManager.AuthenticationResult result) {
        return result != null && result.getFingerprint() != null && sessionUser == result.getUserId()
                && canAuthenticate(sessionUser, result.isStrongBiometric());
    }

    boolean canStart(int userId) {
        // The R1 sensor is strong. A success is checked again using the reported strength.
        return canAuthenticate(userId, true);
    }

    private boolean canAuthenticate(int sessionUser, boolean isStrongBiometric) {
        if (keyguard == null || devicePolicy == null || strongAuth == null) {
            return false;
        }
        try {
            if (ActivityManager.getCurrentUser() != sessionUser || !keyguard.isKeyguardLocked()
                    || (devicePolicy.getKeyguardDisabledFeatures(null, sessionUser)
                        & DevicePolicyManager.KEYGUARD_DISABLE_FINGERPRINT) != 0) {
                return false;
            }
            ILockSettings locks = ILockSettings.Stub.asInterface(
                    ServiceManager.checkService("lock_settings"));
            return locks != null
                    && locks.getStrongAuthForUser(sessionUser)
                       == strongAuth.getStrongAuthForUser(sessionUser)
                    && strongAuth.isBiometricAllowedForUser(isStrongBiometric, sessionUser);
        } catch (RemoteException | RuntimeException failure) {
            return false;
        }
    }
}
