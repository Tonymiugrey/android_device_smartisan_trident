package android.hardware.fingerprint;

import android.os.CancellationSignal;
import android.os.Handler;

public final class FingerprintManager {
    public static final int SENSOR_ID_ANY = -1;
    public static final int FINGERPRINT_ERROR_CANCELED = 5;
    public AuthenticationCallback pending;
    public CancellationSignal cancellation;
    public FingerprintAuthenticateOptions options;
    public int starts;

    public void authenticate(CryptoObject crypto, CancellationSignal cancellation,
            AuthenticationCallback callback, Handler handler, FingerprintAuthenticateOptions options) {
        this.cancellation = cancellation;
        pending = callback;
        this.options = options;
        starts++;
    }

    public static final class CryptoObject {}

    public record AuthenticationResult(int userId) {}

    public abstract static class AuthenticationCallback {
        public void onAuthenticationSucceeded(AuthenticationResult result) {}
        public void onAuthenticationError(int code, CharSequence message) {}
        public void onAuthenticationFailed() {}
        public void onAuthenticationHelp(int code, CharSequence message) {}
        public void onAuthenticationAcquired(int info) {}
    }
}
