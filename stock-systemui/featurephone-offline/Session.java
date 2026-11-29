import java.io.IOException;
import java.util.Objects;

/** System-server seam. Only the trusted owner-user controller should call this. */
final class Session {
    interface Store {
        String read() throws IOException;
        void save(String previous) throws IOException;
        void clear() throws IOException;
    }
    interface Home {
        String current() throws IOException;
        boolean safeToEnter(String previous) throws IOException;
        // Return only after RoleManager completes and resolves the requested HOME.
        void assign(String packageName) throws IOException;
    }
    private final Store journal;
    private final Home home;
    private final String mode;
    Session(Store store, Home home, String mode) {
        this.journal=Objects.requireNonNull(store); this.home=Objects.requireNonNull(home);
        this.mode=Objects.requireNonNull(mode);
    }
    synchronized boolean enter() throws IOException {
        if(journal.read()!=null) return false;
        String previous=home.current();
        if(previous==null || mode.equals(previous) || !home.safeToEnter(previous)) return false;
        journal.save(previous);
        try {
            home.assign(mode);
            if(!mode.equals(home.current())) throw new IOException("Mode HOME not verified");
        } catch(IOException | RuntimeException e) {
            try { recover(); } catch(IOException | RuntimeException x) { e.addSuppressed(x); }
            throw e;
        }
        return true;
    }
    // Run before allowing a new session after boot and on user exit or launcher death.
    synchronized void recover() throws IOException {
        String previous=journal.read();
        if(previous==null) return;
        if(mode.equals(previous)) throw new IOException("Invalid journal");
        String current=home.current();
        if(current==null || mode.equals(current)) {
            home.assign(previous);
            if(!previous.equals(home.current())) throw new IOException("Restore not verified");
        }
        // A different known current HOME represents a user/system decision, not ours to override.
        journal.clear();
    }
}
