import java.io.*;
import java.util.*;
import java.util.function.Consumer;
final class AsyncHomeSessionTest {
  static final String M="feature.home",N="normal.home",X="another.home";
  static class F implements Session.Store,AsyncHomeSession.Roles {
    String saved,cur=N; boolean recorderIdle=true,startDuringJournal; boolean can=true,modeInstalled=true,oldAvailable=true,badClear=false;
    List<Consumer<Boolean>> callbacks=new ArrayList<>();List<String> targets=new ArrayList<>();
    AsyncHomeSession s=new AsyncHomeSession(this,this,M);
    public String read(){return saved;} public void save(String p){if(saved!=null)throw new AssertionError();saved=p;if(startDuringJournal)recorderIdle=false;}
    public void clear()throws IOException{if(badClear)throw new IOException();saved=null;} public String current(){return cur;}
    public boolean recordingAllowsCommit(){return recorderIdle;} public boolean ownerCanEnter(){return can;} public boolean eligible(String p){return p.equals(M)?modeInstalled:oldAvailable;}
    public void assign(String p,Consumer<Boolean> cb){targets.add(p);callbacks.add(cb);}
    void done(int n,boolean result,String current){cur=current;callbacks.get(n).accept(result);}
  }
  public static void main(String[] args)throws Exception{
    F c=new F();c.startDuringJournal=true;assert !c.s.enter()&&c.saved==null&&c.targets.isEmpty();
    c=new F();c.s.enter();c.recorderIdle=false;c.done(0,true,M);assert !c.s.active()&&c.targets.size()==2;
    F f=new F();f.can=false;assert !f.s.enter()&&f.saved==null;
    f.can=true;f.modeInstalled=false;assert !f.s.enter()&&f.saved==null;f.modeInstalled=true;
    assert f.s.enter() && N.equals(f.saved) && !f.s.active();assert !f.s.enter();
    f.s.cancel();f.s.onObservedHome();assert N.equals(f.saved)&&f.targets.size()==1;
    f.done(0,true,M);assert f.targets.equals(Arrays.asList(M,N))&&!f.s.active();f.done(0,true,M);
    assert f.targets.size()==2&&N.equals(f.saved);f.done(1,true,N);assert f.saved==null;
    f=new F();f.s.enter();f.done(0,true,M);assert f.s.active();f.cur=X;f.s.onObservedHome();
    assert !f.s.active()&&f.saved==null&&X.equals(f.cur)&&f.targets.size()==1;
    f=new F();f.s.enter();f.can=false;f.done(0,true,M);assert !f.s.active()&&f.targets.size()==2;
    f.done(1,false,M);assert N.equals(f.saved);f.oldAvailable=false;f.s.onObservedHome();assert f.targets.size()==2;
    f.oldAvailable=true;f.s.onObservedHome();f.done(2,true,N);assert f.saved==null;
    f=new F();f.s.enter();f.done(0,false,null);assert N.equals(f.saved);f.cur=N;f.s.onObservedHome();assert f.saved==null;
    f=new F();f.saved=N;f.s.recover(false);assert N.equals(f.saved)&&f.targets.isEmpty();f.cur=M;f.s.onObservedHome();
    f.done(0,true,N);assert N.equals(f.saved);f.s=new AsyncHomeSession(f,f,M);f.s.recover(true);assert f.saved==null;
    f=new F();f.s.enter();f.done(0,true,M);f.s.cancel();f.badClear=true;f.done(1,true,N);assert f.s.storageError()!=null&&N.equals(f.saved);
    f.badClear=false;f.s.onObservedHome();assert f.saved==null;
    System.out.println("PASS: entry denied/disabled/multi-click; cancel+late success; duplicate result; external HOME; lock; failed/unavailable restore; unresolved current; delayed commit after service restart; proven cold boot; journal failure & retry.");
  }
}
