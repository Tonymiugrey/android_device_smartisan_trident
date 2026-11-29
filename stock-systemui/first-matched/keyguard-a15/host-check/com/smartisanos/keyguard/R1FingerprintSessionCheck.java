package com.smartisanos.keyguard;

import android.hardware.fingerprint.FingerprintManager;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.UserHandle;

public final class R1FingerprintSessionCheck {
    private static final class OriginalCallback extends FingerprintManager.AuthenticationCallback {
        private final R1FingerprintSession session;
        int successes;
        int errors;
        int failures;

        OriginalCallback(R1FingerprintSession session) {
            this.session = session;
        }

        @Override
        public void onAuthenticationSucceeded(FingerprintManager.AuthenticationResult result) {
            check(session.isDeliveringVerifiedResult(), "success is verified during delivery");
            session.cancelDeferredCompletion();
            check(session.deferCompletion(), "original listener may defer verified success");
            check(!session.deferCompletion(), "the same callback cannot be deferred twice");
            successes++;
        }

        @Override
        public void onAuthenticationError(int code, CharSequence message) {
            errors++;
        }

        @Override
        public void onAuthenticationFailed() {
            failures++;
        }
    }

    private static void check(boolean condition, String message) {
        if (!condition) {
            throw new AssertionError(message);
        }
    }

    public static void main(String[] args) {
        FingerprintManager manager = new FingerprintManager();
        R1FingerprintPolicy policy = new R1FingerprintPolicy();
        R1FingerprintSession session = new R1FingerprintSession(manager, new Handler(), policy);
        OriginalCallback original = new OriginalCallback(session);
        check(!session.deferCompletion(), "cannot defer outside a verified callback");

        policy.allowed = false;
        check(!session.start(0, original) && manager.starts == 0, "strong auth blocks startup");
        policy.allowed = true;
        check(session.start(0, original), "start the original authentication flow");
        check(manager.options.getUserId() == 0 && manager.options.getSensorId() == -1,
                "bind the request to its explicit user");
        check(session.start(0, original) && manager.starts == 1, "duplicate start is idempotent");
        FingerprintManager.AuthenticationCallback stale = manager.pending;
        CancellationSignal staleSignal = manager.cancellation;
        stale.onAuthenticationFailed();
        check(original.failures == 1, "a mismatch reaches the original UI");
        session.cancel();
        check(staleSignal.isCanceled(), "cancel reaches the Android signal");
        stale.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(0));
        stale.onAuthenticationError(5, "");
        check(original.successes == 0 && original.errors == 0, "ignore callbacks after cancel");

        check(session.start(0, original), "restart after cancellation");
        stale = manager.pending;
        policy.foregroundUser = 10;
        check(session.start(10, original), "user switch starts a new request");
        stale.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(0));
        check(original.successes == 0, "ignore previous user's result");
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(0));
        check(original.successes == 0 && original.errors == 1, "result user must match");

        check(session.start(10, original), "start after a rejected result");
        policy.allowed = false;
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(10));
        check(original.successes == 0 && original.errors == 2, "recheck policy at completion");
        policy.allowed = true;
        check(session.start(10, original), "start after policy becomes available");
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(10));
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(10));
        check(original.successes == 1, "deliver a valid result once");
        check(!session.isDeliveringVerifiedResult(), "verification is scoped to the callback");
        check(session.consumeDeferredUser() == 10, "completion uses the authenticated user");
        check(session.consumeDeferredUser() == UserHandle.USER_NULL, "completion is one-time");

        check(session.start(10, original), "start for user switch at deferred completion");
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(10));
        policy.foregroundUser = 11;
        check(session.consumeDeferredUser() == UserHandle.USER_NULL, "reject switch before completion");

        check(session.start(11, original), "start for policy change at deferred completion");
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(11));
        policy.allowed = false;
        check(session.consumeDeferredUser() == UserHandle.USER_NULL, "recheck policy at completion");
        policy.allowed = true;

        check(session.start(11, original), "start before lockscreen transition");
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(11));
        session.cancel();
        check(session.consumeDeferredUser() == UserHandle.USER_NULL, "cancel invalidates completion");

        check(session.start(11, original), "start before a canceled original animation");
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(11));
        session.cancelDeferredCompletion();
        check(session.consumeDeferredUser() == UserHandle.USER_NULL, "cancel original completion");

        check(session.start(11, original), "start before a newer authentication");
        manager.pending.onAuthenticationSucceeded(new FingerprintManager.AuthenticationResult(11));
        check(session.start(11, original), "new request replaces previous completed request");
        check(session.consumeDeferredUser() == UserHandle.USER_NULL, "new request invalidates result");
        System.out.println("PASS Android 15 fingerprint session ordering and result delivery");
    }
}
