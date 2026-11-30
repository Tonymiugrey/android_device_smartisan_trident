package com.android.systemui.screenshot.r1port;
import java.util.function.BooleanSupplier;

/** Main-thread-only one-shot authorization held by one original crop window. */
final class SosCropConfirm {
    private final BooleanSupplier allowed;
    private boolean armed, resolved;
    SosCropConfirm(BooleanSupplier allowed) { this.allowed = allowed; }

    boolean arm() {
        if (armed || resolved || !allowed.getAsBoolean()) return false;
        armed = true;
        return true;
    }

    boolean confirm() {
        if (!armed || resolved) return false;
        resolved = true;
        return allowed.getAsBoolean();
    }

    void cancel() { resolved = true; }
}
