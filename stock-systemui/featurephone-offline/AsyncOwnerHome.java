/** Connects the existing real RoleManager seam, without a second HOME owner or journal. */
final class AsyncOwnerHome implements OwnerModeBackend.Home {
    private final AsyncHomeSession session;
    AsyncOwnerHome(AsyncHomeSession session) { this.session=session; }
    public void observe(Runnable changed) { session.observe(changed); }
    public boolean enter() throws java.io.IOException { return session.enter(); }
    public boolean active() { return session.active(); }
    public void cancel() { session.cancel(); }
    public void recover(boolean provenColdBoot) throws java.io.IOException {
        session.recover(provenColdBoot);
    }
    public boolean recoveryComplete() throws java.io.IOException { return session.recoveryComplete(); }
}
