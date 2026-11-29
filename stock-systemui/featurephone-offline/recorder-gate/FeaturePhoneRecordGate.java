package com.smartisanos.r1.featurephone;
import android.app.ActivityManager;
import android.content.Context;
import android.media.projection.IMediaProjectionManager;
import android.media.projection.MediaProjectionInfo;
import android.os.IBinder;
import android.os.RemoteException;
import android.os.ServiceManager;
import android.provider.Settings;
public final class FeaturePhoneRecordGate {
  private FeaturePhoneRecordGate(){}
  private static final DialogOwners owners=new DialogOwners();
  public static void shown(Object d){owners.open(d,foreground());}
  public static void userSwitched(){owners.invalidate();}
  public static void dismissed(Object d){owners.dismiss(d);}
  private static int foreground(){try{return ActivityManager.getCurrentUser();}catch(RuntimeException e){return -1;}}
  public static int takeOwnerIfIdle(Context c,Object d){
    return owners.takeIfIdle(d,c==null?null:source(c));
  }
  public static boolean canEnterForOwner(Context c,int expected){
    return c!=null && RecorderGate.canEnter(source(c),expected);
  }
  static int snapshot(final Context c){
    if(c==null)return RecorderGate.UNKNOWN;
    return RecorderGate.state(source(c));
  }
  private static RecorderGate.Source source(final Context c){return new RecorderGate.Source() {
      public int user(){return ActivityManager.getCurrentUser();}
      public int status(){return Settings.Global.getInt(c.getContentResolver(),"screen_recorder_status",0);}
      public RecorderGate.Owner projection() throws RemoteException {
        // MediaProjectionManager.getActiveProjectionInfo() collapses RemoteException to null.
        // Use its typed system-server API; same caller and permission. Never stop/create projection.
        IBinder b=ServiceManager.checkService(Context.MEDIA_PROJECTION_SERVICE);
        if(b==null)throw new RemoteException("projection unavailable");
        IMediaProjectionManager manager=IMediaProjectionManager.Stub.asInterface(b);
        MediaProjectionInfo info=manager.getActiveProjectionInfo();
        if(info==null)return null;
        if(info.getUserHandle()==null || info.getPackageName()==null)throw new IllegalStateException();
        return new RecorderGate.Owner(info.getUserHandle().getIdentifier(), info.getPackageName());
      }
    };
  }
  /** Row still has unconditional capability gate. While unknown, do not offer a transition. */
  public static boolean shouldHold(Context c){return snapshot(c)!=RecorderGate.IDLE;}
}
