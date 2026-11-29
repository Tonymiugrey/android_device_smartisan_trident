import java.io.IOException;
import java.util.EnumSet;

/**
 * Offline, serialized system-server coordinator. No Binder registration and no APK dependency.
 * Policy values represent implemented and verified effects, not user/device flags.
 */
final class OwnerModeBackend {
    enum RequiredContract { POWER_AND_PLUG_POLICY, LOCATION_PROVIDERS, SYSTEM_POLICY }
    enum State { OFF, ENTERING, ACTIVE, RECOVERING }
    interface Authority {
        // Called while still on the external Binder entry, before dispatch/clearing identity.
        void enforceDevicePowerAndOwner();
        // Trusted observation on the controller handler (not the earlier UI snapshot).
        boolean canCommit();
    }
    interface Home {
        void observe(Runnable changed);
        boolean enter() throws IOException;
        boolean active();
        void cancel();
        void recover(boolean provenColdBoot) throws IOException;
        boolean recoveryComplete() throws IOException;
    }
    private final Authority permissions;
    private final Home home;
    private final OwnedScalarSettings settings;
    private final EnumSet<RequiredContract> missing;
    private State state = State.RECOVERING; // service starts fail-closed until known state is restored
    private IOException fault;
    private boolean restoreInProgress;

    OwnerModeBackend(Authority authority, Home home, OwnedScalarSettings settings,
                     EnumSet<RequiredContract> unsupported) {
        this.permissions = authority;
        this.home = home;
        this.settings = settings;
        this.missing = unsupported.clone();
        this.home.observe(this::onHomeChanged);
    }
    // Real Binder's calling identity exists on a different thread from the controller. Do not
    // enqueue caller-controlled Runnables; entry adapter calls authorize() before selecting enter/exit.
    void authorize() { permissions.enforceDevicePowerAndOwner(); }
    // All remaining methods/callbacks on the same handler. Package-local, no exported entry.
    State state() { return state; }
    IOException fault() { return fault; }
    EnumSet<RequiredContract> unsupported() { return missing.clone(); }

    boolean enter() throws IOException {
        if (state != State.OFF || !missing.isEmpty() || !permissions.canCommit()) return false;
        state = State.ENTERING;
        try {
            // Disk write in HOME sequence is followed by its own fresh recording/owner check.
            if (home.enter()) return true;
        } catch (IOException | RuntimeException e) {
            rollback();
            if (fault != null && fault != e) e.addSuppressed(fault);
            throw e;
        }
        rollback();
        return false;
    }
    void onHomeChanged() {
        if (state == State.ACTIVE) {
            try { if (!home.active()) rollback(); }
            catch (RuntimeException e) {
                rollback();
                IOException r = new IOException("Current HOME unavailable",e);
                if (fault != null) r.addSuppressed(fault);
                fault=r;
            }
            return;
        }
        if (state == State.RECOVERING && !restoreInProgress) { rollback(); return; }
        if (state != State.ENTERING) return;
        try {
            if (home.active() && permissions.canCommit()
                    && settings.enter() && permissions.canCommit() && home.active()) {
                state = State.ACTIVE;
                return;
            }
            rollback();
        } catch (IOException | RuntimeException e) {
            rollback();
            IOException failure = new IOException("Could not enter owner mode", e);
            if (fault != null) failure.addSuppressed(fault);
            fault = failure;
        }
    }
    void exit() { rollback(); }
    void recover(boolean provenColdBoot) {
        state = State.RECOVERING;
        try { home.recover(provenColdBoot); }
        catch (IOException | RuntimeException e) {
            rollback();
            IOException recovery = new IOException("HOME recovery failed", e);
            if (fault != null) recovery.addSuppressed(fault);
            state = State.RECOVERING;
            fault = recovery;
            return;
        }
        rollback();
    }
    private void rollback() {
        if (restoreInProgress) return;
        state = State.RECOVERING;
        restoreInProgress = true;
        IOException failure = null;
        try { settings.restore(); }
        catch (IOException | RuntimeException e) { failure = new IOException("Scalar recovery failed", e); }
        try {
            home.cancel();
            if (home.recoveryComplete() && failure == null) { state = State.OFF; }
        } catch (IOException | RuntimeException e) {
            if (failure == null) failure = new IOException("HOME recovery failed", e);
            else failure.addSuppressed(e);
        } finally {
            restoreInProgress = false;
            fault = failure;
        }
    }
}
