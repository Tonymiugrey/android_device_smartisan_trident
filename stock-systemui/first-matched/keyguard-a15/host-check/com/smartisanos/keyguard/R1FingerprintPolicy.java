package com.smartisanos.keyguard;

import android.hardware.fingerprint.FingerprintManager;

/** Host-only service state for the cancellation and callback ordering tests. */
final class R1FingerprintPolicy {
    int foregroundUser;
    boolean allowed = true;

    boolean canStart(int userId) {
        return allowed && foregroundUser == userId;
    }

    boolean accepts(int userId, FingerprintManager.AuthenticationResult result) {
        return canStart(userId) && result.userId() == userId;
    }
}
