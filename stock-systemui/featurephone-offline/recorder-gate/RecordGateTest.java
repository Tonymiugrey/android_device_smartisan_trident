package com.smartisanos.r1.featurephone;
final class RecordGateTest {
 static final class S implements RecorderGate.Source {
  int u=0,v=1,queries=0,users=0,reads=0; boolean switchUser,stopped,dead;
  RecorderGate.Owner owner=new RecorderGate.Owner(0,RecorderGate.RECORDER);
  public int user(){return switchUser && ++users>1?10:u;}
  public int status(){return stopped && ++reads>1 ? 0 : v;}
  public RecorderGate.Owner projection()throws Exception{queries++;if(dead)throw new Exception("service died");return owner;}
 }
 public static void main(String[] args){
  S s=new S();assert RecorderGate.state(s)==1;
  s.v=0;s.queries=0;assert RecorderGate.state(s)==0&&s.queries==0;
  s=new S();s.owner=null;assert RecorderGate.state(s)==0;
  s.owner=new RecorderGate.Owner(10,RecorderGate.RECORDER);assert RecorderGate.state(s)==0;
  s.owner=new RecorderGate.Owner(0,"other.app");assert RecorderGate.state(s)==0;
  s=new S();s.dead=true;assert RecorderGate.state(s)==2;
  s=new S();s.switchUser=true;assert RecorderGate.state(s)==2;
  s=new S();s.stopped=true;assert RecorderGate.state(s)==0;
  s=new S();s.v=2;assert RecorderGate.state(s)==0&&s.queries==0;
  s=new S();s.u=-1;assert RecorderGate.state(s)==2;
  assert RecorderGate.state(null)==2;
  DialogOwners tickets=new DialogOwners();Object first=new Object(),second=new Object();
  s=new S();s.v=0;tickets.open(first,0);s.v=1;assert tickets.takeIfIdle(first,s)<0;
  s.v=0;assert tickets.takeIfIdle(first,s)<0; // consumed rejection cannot replay.
  s=new S();tickets.open(first,0);s.v=0;assert tickets.takeIfIdle(first,s)==0;
  s.v=1;assert !RecorderGate.canEnter(s,0); // begins after submission, before commit
  s=new S();s.v=1;s.owner=new RecorderGate.Owner(0,"unrelated");tickets.open(first,0);assert tickets.takeIfIdle(first,s)==0;
  s=new S();s.v=0;tickets.open(first,0);s.u=10;assert tickets.takeIfIdle(first,s)<0;
  s=new S();s.v=0;tickets.open(first,10);assert tickets.takeIfIdle(first,s)<0;
  s=new S();tickets.open(first,0);s.dead=true;assert tickets.takeIfIdle(first,s)<0;
  s=new S();s.v=0;tickets.open(first,0);tickets.open(second,0);assert tickets.takeIfIdle(first,s)<0;
  tickets.dismiss(first);assert tickets.takeIfIdle(second,s)==0;tickets.open(second,0);tickets.dismiss(second);assert tickets.takeIfIdle(second,s)<0;
  tickets.open(first,0);s.u=10;tickets.invalidate();s.u=0;assert tickets.takeIfIdle(first,s)<0;
  System.out.println("PASS show-submit-commit: recording starts/stops between steps, owner changes, other projector, unknown, stale/replaced/dismissed dialog and replay.");
  System.out.println("PASS 11 recording-gate cases; idle, stale, matched exact app/user, foreign projection, user switch, death/unknown, stopped during read.");
 }
}
