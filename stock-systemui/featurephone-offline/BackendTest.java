import java.io.IOException;
import java.util.EnumSet;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.function.Consumer;
final class BackendTest {
 static final class Fixture implements Session.Store, AsyncHomeSession.Roles,
           OwnedScalarSettings.Provider, OwnerModeBackend.Authority {
   String journal, selected="old"; Consumer<Boolean> done; String pending; AsyncHomeSession session; int failingReads, assigns; boolean gate=true, allowed=true, badRestore=false, badScalarRestore=false;
   Map<OwnedScalarSettings.Key,String> values=new LinkedHashMap<>(), scalars;
   OwnerModeBackend make(EnumSet<OwnerModeBackend.RequiredContract> missing) {
     session=new AsyncHomeSession(this,this,"mode");
     return new OwnerModeBackend(this,new AsyncOwnerHome(session),
             new OwnedScalarSettings(this,new OwnedScalarSettings.Journal(){
                public Map<OwnedScalarSettings.Key,String> load(){return scalars;}
                public void save(Map<OwnedScalarSettings.Key,String> values){scalars=new LinkedHashMap<>(values);}
                public void clear(){scalars=null;}
             }), missing);
   }
   public boolean canCommit(){return gate;}
   public void enforceDevicePowerAndOwner(){if(!allowed)throw new SecurityException();}
   public String read(){return journal;}
   public void save(String value){journal=value;}
   public void clear()throws IOException {if(badRestore)throw new IOException("journal failed");journal=null;}
   public String current(){if(failingReads>0){failingReads--;throw new IllegalStateException("role temporarily unavailable");}return selected;}
   public boolean eligible(String pkg){return pkg != null;}
   public boolean ownerCanEnter(){return gate;}
   public boolean recordingAllowsCommit(){return gate;}
   public void assign(String pkg,Consumer<Boolean> cb){if(done!=null)throw new AssertionError();pending=pkg;done=cb;assigns++;}
   void complete(){Consumer<Boolean> d=done;done=null;selected=pending;pending=null;d.accept(true);}
   public String read(OwnedScalarSettings.Key key){return values.get(key);}
   public void write(OwnedScalarSettings.Key key,String value)throws IOException {
      if(badScalarRestore && value==null)throw new IOException("temporary provider failure");
      if(value==null)values.remove(key);else values.put(key,value);
   }
 }
 static void state(OwnerModeBackend b,OwnerModeBackend.State s){if(b.state()!=s)throw new AssertionError(b.state()+" versus "+s);}
 static final EnumSet<OwnerModeBackend.RequiredContract> READY=EnumSet.noneOf(OwnerModeBackend.RequiredContract.class);
 public static void main(String[] args)throws IOException {
   Fixture a=new Fixture(); OwnerModeBackend b=a.make(EnumSet.allOf(OwnerModeBackend.RequiredContract.class));
   b.recover(true); assert !b.enter() && a.pending==null && a.values.isEmpty();
   a.allowed=false; try{b.authorize();throw new AssertionError();}catch(SecurityException expected){}
   a=new Fixture(); b=a.make(READY); b.recover(true); assert b.enter();
   state(b,OwnerModeBackend.State.ENTERING); assert a.values.isEmpty();
   a.complete(); state(b,OwnerModeBackend.State.ACTIVE);assert a.values.size()==2;
   b.exit(); state(b,OwnerModeBackend.State.RECOVERING); assert a.values.isEmpty();
   a.complete(); state(b,OwnerModeBackend.State.OFF);
   a=new Fixture();b=a.make(READY);b.recover(true);assert b.enter();a.gate=false;a.complete();
   state(b,OwnerModeBackend.State.RECOVERING);assert a.values.isEmpty();a.complete();state(b,OwnerModeBackend.State.OFF);
   a=new Fixture();b=a.make(READY);b.recover(true);assert b.enter();b.exit();a.complete();
   state(b,OwnerModeBackend.State.RECOVERING);assert a.values.isEmpty();a.complete();state(b,OwnerModeBackend.State.OFF);
   a=new Fixture();b=a.make(READY);b.recover(true);assert b.enter();a.complete();
   a.badScalarRestore=true;b.exit();assert b.fault()!=null;a.complete();
   state(b,OwnerModeBackend.State.RECOVERING);assert a.selected.equals("old") && a.scalars!=null;
   a.badScalarRestore=false;b.exit();state(b,OwnerModeBackend.State.OFF);assert a.values.isEmpty();
   a=new Fixture();b=a.make(READY);b.recover(true);assert b.enter();a.complete();
   // Simulated system-server death with native role and both journals surviving.
   b=a.make(READY);b.recover(true);state(b,OwnerModeBackend.State.RECOVERING);
   assert a.values.isEmpty();a.complete();state(b,OwnerModeBackend.State.OFF);
   // ACTIVE observation fault must not escape, re-read, clear, or activate again.
   a=new Fixture();b=a.make(READY);b.recover(true);assert b.enter();a.complete();
   a.failingReads=1;a.session.onObservedHome();
   state(b,OwnerModeBackend.State.RECOVERING);assert a.journal.equals("old") && a.pending==null && b.fault()!=null;
   assert !b.enter();a.session.onObservedHome();assert a.pending.equals("old");a.complete();
   state(b,OwnerModeBackend.State.OFF);
   // Native enter completes late but its readback fails. Duplicate result cannot commit.
   a=new Fixture();b=a.make(READY);b.recover(true);assert b.enter();assert !b.enter() && a.assigns==1;
   Consumer<Boolean> late=a.done;a.failingReads=1;a.complete();late.accept(true);
   state(b,OwnerModeBackend.State.RECOVERING);assert a.assigns==1 && a.journal.equals("old") && a.values.isEmpty();
   a.session.onObservedHome();assert a.assigns==2;
   // Native restore completes but its readback fails. Duplicate does not clear journal.
   late=a.done;a.failingReads=1;a.complete();late.accept(true);
   state(b,OwnerModeBackend.State.RECOVERING);assert a.assigns==2 && a.journal.equals("old");
   a.session.onObservedHome();state(b,OwnerModeBackend.State.OFF);assert a.assigns==2 && a.journal==null;
   System.out.println("PASS ACTIVE read fault; late enter/restore read faults; idempotent same-toggle and duplicate callbacks; fresh retry");
   System.out.println("PASS scalar restore retries without preventing HOME recovery; cold-start recovery uses both journals");
   System.out.println("PASS owner permission, missing contracts, callback enter, exit, recorder race and late grant");
 }
}
