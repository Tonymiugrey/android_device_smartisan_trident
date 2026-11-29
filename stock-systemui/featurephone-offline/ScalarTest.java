import java.io.*;import java.util.*;
final class ScalarTest{
 static final OwnedScalarSettings.Key H=OwnedScalarSettings.Key.HAPTIC,T=OwnedScalarSettings.Key.SCREEN_TIMEOUT;
 static final class F implements OwnedScalarSettings.Journal,OwnedScalarSettings.Provider{
  Map<OwnedScalarSettings.Key,String> db=new HashMap<>(), log;
  boolean faultT, clearFailure, afterWrite; int arms; final OwnedScalarSettings s=new OwnedScalarSettings(this,this);
  public String read(OwnedScalarSettings.Key k){return db.get(k);}
  public void write(OwnedScalarSettings.Key k,String v)throws IOException{
   if(k==T&&faultT&&!afterWrite)throw new IOException("before");
   if(v==null)db.remove(k);else db.put(k,v);
   if(k==T&&faultT&&afterWrite){faultT=false;throw new IOException("after");}
  }
  public Map<OwnedScalarSettings.Key,String> load(){return log==null?null:new LinkedHashMap<>(log);}
  public void save(Map<OwnedScalarSettings.Key,String> m){log=new LinkedHashMap<>(m);arms++;}
  public void clear()throws IOException{if(clearFailure)throw new IOException();log=null;}
 }
 public static void main(String[] args)throws Exception{
  F f=new F();f.db.put(H,"1");f.db.put(T,"90000");assert f.s.enter()&&!f.s.enter();
  assert f.db.get(H).equals("0")&&f.db.get(T).equals("15000")&&f.arms==3;
  f.db.put(T,"40000");new OwnedScalarSettings(f,f).restore();assert f.db.get(T).equals("40000")&&f.db.get(H).equals("1")&&f.log==null;
  f=new F();assert f.s.enter();f.s.restore();assert f.db.isEmpty();
  f=new F();f.db.put(H,"0");f.db.put(T,"15000");assert f.s.enter()&&f.log.isEmpty();f.s.restore();assert f.db.size()==2;
  f=new F();f.db.put(H,"1");f.faultT=true;try{f.s.enter();throw new AssertionError();}catch(IOException expected){}
  assert f.log==null&&f.db.get(H).equals("1")&&!f.db.containsKey(T);
  f=new F();f.db.put(H,"1");f.faultT=true;f.afterWrite=true;try{f.s.enter();throw new AssertionError();}catch(IOException expected){}
  assert f.log==null&&f.db.get(H).equals("1")&&!f.db.containsKey(T);
  f=new F();f.s.enter();f.clearFailure=true;try{f.s.restore();throw new AssertionError();}catch(IOException expected){}
  assert f.log!=null;f.clearFailure=false;f.s.restore();assert f.log==null&&f.db.isEmpty();
  System.out.println("PASS scalar enter/exit; no-op and absent overrides; per-key journal; interrupted pre/post mutation; external value; restart and retry.");
 }
}
