package com.smartisanos.r1.featurephone;
import java.lang.ref.WeakReference;
/** Weak identity of the currently displayed OEM dialog. Only one confirmation per opening. */
final class DialogOwners {
 private WeakReference<Object> live=new WeakReference<>(null);private int user=-1;
 synchronized void open(Object d,int u){live=new WeakReference<>(d);user=d==null?-1:u;}
 synchronized int take(Object d){if(d==null||d!=live.get())return -1;int x=user;live.clear();user=-1;return x;}
 synchronized int takeIfIdle(Object d,RecorderGate.Source s){
    int expected=take(d);return RecorderGate.canEnter(s,expected)?expected:-1;
 }
 synchronized void invalidate(){live.clear();user=-1;}
 synchronized void dismiss(Object d){if(d!=null&&d==live.get()){live.clear();user=-1;}}
}
