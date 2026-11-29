package com.smartisanos.keyguard;

import android.hardware.fingerprint.FingerprintAuthenticateOptions;
import android.hardware.fingerprint.FingerprintManager;
import android.os.CancellationSignal;
import android.os.Handler;
import android.os.Looper;
import android.os.UserHandle;
import android.util.Log;

/** Routes the original keyguard fingerprint callbacks through Android 15. */
final class R1FingerprintSession {
    private static final String TAG = "R1FingerprintSession";

    private final FingerprintManager fingerprintManager;
    private final Handler handler;
    private final R1FingerprintPolicy policy;
    private Request active;
    private AcceptedResult delivering;
    private AcceptedResult deferred;

    R1FingerprintSession(FingerprintManager fingerprintManager, Handler handler,
            R1FingerprintPolicy policy) {
        this.fingerprintManager = fingerprintManager;
        this.handler = handler;
        this.policy = policy;
    }

    boolean start(int userId, FingerprintManager.AuthenticationCallback callback) {
        checkHandler();
        if (fingerprintManager == null || callback == null || !policy.canStart(userId)) {
            cancel();
            return false;
        }
        if (active != null && active.userId == userId && active.callback == callback) {
            return true;
        }
        cancel();
        Request request = new Request(userId, callback);
        active = request;
        try {
            FingerprintAuthenticateOptions options = new FingerprintAuthenticateOptions.Builder()
                    .setUserId(userId)
                    .setSensorId(FingerprintManager.SENSOR_ID_ANY)
                    .build();
            fingerprintManager.authenticate(null, request.cancellation, request, handler, options);
            return active == request;
        } catch (RuntimeException failure) {
            if (active == request) {
                cancel();
            }
            Log.w(TAG, "Unable to start fingerprint authentication", failure);
            return false;
        }
    }

    boolean hasPendingCompletion() {
        checkHandler();
        return deferred != null || delivering != null;
    }

    boolean canListen(int userId) {
        checkHandler();
        if (!policy.canStart(userId)) {
            cancel();
            return false;
        }
        return true;
    }

    void cancel() {
        checkHandler();
        Request canceled = active;
        active = null;
        delivering = null;
        deferred = null;
        if (canceled != null) {
            try {
                canceled.cancellation.cancel();
            } catch (RuntimeException failure) {
                Log.w(TAG, "Unable to cancel fingerprint authentication", failure);
            }
        }
    }

    /** Limits the original success listener to a verified platform callback. */
    boolean isDeliveringVerifiedResult() {
        checkHandler();
        return delivering != null;
    }

    /** Called when the original listener schedules its delayed completion runnable. */
    boolean deferCompletion() {
        checkHandler();
        if (delivering == null || delivering.used) {
            return false;
        }
        delivering.used = true;
        deferred = delivering;
        return true;
    }

    /** Called when the original keyguard cancels a pending completion. */
    void cancelDeferredCompletion() {
        checkHandler();
        deferred = null;
    }

    /** Rechecks the bound user and platform policy just before the original unlock dispatch. */
    int consumeDeferredUser() {
        checkHandler();
        AcceptedResult completion = deferred;
        deferred = null;
        if (completion == null || !policy.accepts(completion.userId, completion.result)) {
            return UserHandle.USER_NULL;
        }
        return completion.userId;
    }

    private void checkHandler() {
        if (Looper.myLooper() != handler.getLooper()) {
            throw new IllegalStateException("Fingerprint session must run on its owner handler");
        }
    }

    private static final class AcceptedResult {
        final int userId;
        final FingerprintManager.AuthenticationResult result;
        boolean used;

        AcceptedResult(int userId, FingerprintManager.AuthenticationResult result) {
            this.userId = userId;
            this.result = result;
        }
    }

    private final class Request extends FingerprintManager.AuthenticationCallback {
        final int userId;
        final FingerprintManager.AuthenticationCallback callback;
        final CancellationSignal cancellation = new CancellationSignal();

        Request(int userId, FingerprintManager.AuthenticationCallback callback) {
            this.userId = userId;
            this.callback = callback;
        }

        @Override
        public void onAuthenticationSucceeded(FingerprintManager.AuthenticationResult result) {
            checkHandler();
            if (active != this) {
                return;
            }
            active = null;
            if (policy.accepts(userId, result)) {
                delivering = new AcceptedResult(userId, result);
                try {
                    callback.onAuthenticationSucceeded(result);
                } catch (RuntimeException failure) {
                    deferred = null;
                    throw failure;
                } finally {
                    delivering = null;
                }
            } else {
                callback.onAuthenticationError(FingerprintManager.FINGERPRINT_ERROR_CANCELED, "");
            }
        }

        @Override
        public void onAuthenticationError(int code, CharSequence message) {
            checkHandler();
            if (active == this) {
                active = null;
                callback.onAuthenticationError(code, message);
            }
        }

        @Override
        public void onAuthenticationFailed() {
            checkHandler();
            if (active == this) {
                callback.onAuthenticationFailed();
            }
        }

        @Override
        public void onAuthenticationHelp(int code, CharSequence message) {
            checkHandler();
            if (active == this) {
                callback.onAuthenticationHelp(code, message);
            }
        }

        @Override
        public void onAuthenticationAcquired(int info) {
            checkHandler();
            if (active == this) {
                callback.onAuthenticationAcquired(info);
            }
        }
    }
}
