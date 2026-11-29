import java.io.IOException;
import java.util.function.Consumer;

/** A single owner user's controller. Its serialized handler runs every method and callback.
 * active is only true AFTER verified role and actual current HOME both agree.
 * This switch must be behind the privileged controller's preconditions, never exposed.
 */
final class AsyncHomeSession {
 interface Roles {
     /** A single confirmed HOME: actual default activity and role agree. Null is indeterminate. */
     String current();
     boolean eligible(String previous);
     boolean ownerCanEnter();
     boolean recordingAllowsCommit();
     /** Must complete on same serialized handler. No callback is never treated as success. */
     void assign(String pkg, Consumer<Boolean> done);
 }
 private final Session.Store journal;
 private final Roles roles;
 private final String mode;
 private long epoch;
 private boolean entering, restoring, exit, active, uncertain;
 private String previous;
 private IOException storageError;
 private boolean awaitFreshObservation;
 private void observationFailed(RuntimeException failure){
   active=false; exit=true; awaitFreshObservation=true;
   storageError=new IOException("HOME observation failed",failure);
 }
 private void notifyChanged(){
   try { changed.run(); } catch(RuntimeException e){ observationFailed(e); }
 }
 private void safelyObserve(Runnable fn){
   try {fn.run();} catch(RuntimeException e){ observationFailed(e); }
   notifyChanged();
 }
 private Runnable changed=()->{};
 void observe(Runnable listener){changed=listener;}
 boolean recoveryComplete() throws IOException {
   if(storageError != null)throw storageError;
   return !entering && !restoring && !active && journal.read()==null;
 }
 AsyncHomeSession(Session.Store j, Roles roles, String mode){this.journal=j;this.roles=roles;this.mode=mode;}
 boolean active(){
   if(!active || exit)return false;
   try { return mode.equals(roles.current()); }
   catch(RuntimeException e){ observationFailed(e); return false; }
 }
 IOException storageError(){return storageError;}
 /** User has requested entry and the privileged caller already checked policy. */
 boolean enter() throws IOException {
   if(entering||restoring||active||uncertain||journal.read()!=null) return false;
   String p=roles.current();
   if(p==null || p.equals(mode)|| !roles.eligible(p)||!roles.eligible(mode)||!roles.ownerCanEnter()||!roles.recordingAllowsCommit())return false;
   journal.save(p); previous=p; exit=false;
   // The QS click is not authority. Re-read the live recording gate and current owner after
   // durable journal I/O, immediately before any native HOME mutation.
   if(!roles.ownerCanEnter() || !roles.recordingAllowsCommit() || !p.equals(roles.current())){
       exit=true;reconcile();return false;
   }
   entering=true; final long id=++epoch;
   try {roles.assign(mode, ok->{
     if(id!=epoch || !entering)return;
     entering=false;
     safelyObserve(()->{
       if(!exit && Boolean.TRUE.equals(ok) && mode.equals(roles.current()) && roles.eligible(previous)
           && roles.ownerCanEnter() && roles.recordingAllowsCommit()){active=true;return;}
       exit=true; reconcile();
     });
   });} catch(RuntimeException e){entering=false;exit=true;uncertain=true;reconcile();throw e;}
   return true;
 }
 /** Exit, lock/user invalidation, or watchdog: do not clear until pending request finishes. */
 void cancel(){exit=true;active=false;reconcile();}
 /** Invoke on matching owner's HOME changes, and on explicit retry after role service recovers. */
 void onObservedHome(){safelyObserve(()->{
   if(awaitFreshObservation){awaitFreshObservation=false;storageError=null;}
   if(active && !mode.equals(roles.current())){exit=true;active=false;}
   reconcile();
 });}
 /** On system-server restart old remote operation may still execute; on true cold boot it cannot. */
 void recover(boolean provenColdBoot) throws IOException {
    if(entering||restoring||active)return;
    previous=journal.read();exit=true;uncertain=!provenColdBoot;awaitFreshObservation=false;storageError=null;reconcile();
 }
 private void safeRestoreObservation() {
   // During callback failure keep the journal pending and wait for a fresh event/retry.
   try {
     if(!previous.equals(roles.current()))throw new IllegalStateException("native HOME restore not verified");
     reconcile();
   }catch(RuntimeException e){observationFailed(e);}
   // Let coordinator publish RECOVERING/OFF; no blind re-drive from uncertain callback.
   notifyChanged();
 }
 private void reconcile() {
   if(!exit || previous==null || restoring || entering || awaitFreshObservation)return;
   String c=roles.current();
   if(c==null) return; // ResolverActivity/unknown/multiple defaults are not proof of user choice.
   if(!mode.equals(c)){
     if(uncertain)return; // Keep observing late role commit; retain journal until real cold boot.
     try {journal.clear();previous=null;storageError=null;}catch(IOException e){storageError=e;}
     return;
   }
   // Do not restore over an external HOME. If it is ours, restore the saved choice only if eligible.
   if(!roles.eligible(previous))return;
   restoring=true;final long id=++epoch;
   try {roles.assign(previous, ok->{
     if(id!=epoch || !restoring)return;
     restoring=false;
     // No recursion or forced retry on failure: re-evaluate on a new role event or explicit retry.
     if(Boolean.TRUE.equals(ok))safeRestoreObservation();
     else { observationFailed(new IllegalStateException("native HOME restore rejected"));notifyChanged(); }
   });}catch(RuntimeException e){restoring=false;uncertain=true;throw e;}
 }
}
