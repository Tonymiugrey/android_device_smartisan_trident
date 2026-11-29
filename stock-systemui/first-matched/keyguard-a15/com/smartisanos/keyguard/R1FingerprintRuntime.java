package com.smartisanos.keyguard;

import android.content.Context;
import android.hardware.fingerprint.FingerprintManager;
import android.os.Handler;
import android.util.Log;
import com.android.internal.widget.LockPatternUtils;

/** Registers the platform signals used to refresh the original fingerprint UI. */
final class R1FingerprintRuntime {
    private static final String TAG = "R1FingerprintRuntime";

    private R1FingerprintRuntime() {}

    static R1FingerprintSession create(Context context, FingerprintManager fingerprints,
            Handler handler, KeyguardFingerprintManager.StateListener listener) {
        if (fingerprints == null) {
            return null;
        }
        try {
            LockPatternUtils locks = new LockPatternUtils(context);
            LockPatternUtils.StrongAuthTracker tracker = new LockPatternUtils.StrongAuthTracker(
                    context, handler.getLooper()) {
                @Override
                public void onStrongAuthRequiredChanged(int userId) {
                    listener.onFingerprintPolicyChanged();
                }

                @Override
                public void onIsNonStrongBiometricAllowedChanged(int userId) {
                    listener.onFingerprintPolicyChanged();
                }
            };
            locks.registerStrongAuthTracker(tracker);
            try {
                fingerprints.addLockoutResetCallback(new FingerprintManager.LockoutResetCallback() {
                    @Override
                    public void onLockoutReset(int sensorId) {
                        handler.post(new Runnable() {
                            @Override
                            public void run() {
                                listener.onFingerprintLockoutReset();
                            }
                        });
                    }
                });
            } catch (RuntimeException failure) {
                Log.w(TAG, "Unable to observe fingerprint lockout reset", failure);
            }
            return new R1FingerprintSession(fingerprints, handler,
                    new R1FingerprintPolicy(context, tracker));
        } catch (RuntimeException failure) {
            Log.w(TAG, "Unable to register fingerprint policy tracker", failure);
            return null;
        }
    }
}
