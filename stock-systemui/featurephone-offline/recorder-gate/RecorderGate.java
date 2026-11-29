package com.smartisanos.r1.featurephone;
final class RecorderGate {
  static final int IDLE=0,RECORDING=1,UNKNOWN=2;
  static final String RECORDER="com.smartisanos.screenrecorder";
  static final class Owner {final int user;final String pkg;Owner(int u,String p){user=u;pkg=p;}}
  interface Source {int user() throws Exception;int status()throws Exception;Owner projection()throws Exception;}
  static boolean canEnter(Source s,int expected){
    if(s==null||expected!=0)return false;
    try{return s.user()==expected && state(s)==IDLE && s.user()==expected;}
    catch(Exception e){return false;}
  }
  static int state(Source s){
    if(s==null)return UNKNOWN;
    try {
      final int before=s.user();
      if(before<0)return UNKNOWN;
      int bit=s.status();
      if(bit!=1)return before==s.user()?IDLE:UNKNOWN;
      Owner p=s.projection();
      if(before!=s.user())return UNKNOWN;
      if(p==null || p.user!=before || !RECORDER.equals(p.pkg))return IDLE;
      // Re-read after projection query so cancel, stop, shutdown and secondary-user changes don't
      // treat an old producer bit as current. This is a snapshot, not a cross-service transaction.
      int latest=s.status();
      if(before!=s.user())return UNKNOWN;
      return latest==1?RECORDING:IDLE;
    }catch(Exception unavailable){return UNKNOWN;}
  }
}
