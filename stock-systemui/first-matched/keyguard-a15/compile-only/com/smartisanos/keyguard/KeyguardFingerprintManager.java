package com.smartisanos.keyguard;

/** Compilation signatures for the original DEX interface, excluded from the APK. */
final class KeyguardFingerprintManager {
    interface StateListener {
        void onFingerprintLockoutReset();
        void onFingerprintPolicyChanged();
    }
}
