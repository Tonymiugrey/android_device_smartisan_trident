package com.android.systemui.screenshot.r1port;
import android.app.Service;
import android.app.admin.DevicePolicyManager;
import android.content.*;
import android.net.Uri;
import android.os.*;
import com.android.internal.util.ScreenshotRequest;
import java.util.concurrent.*;

/** Delegate onBind/onUnbind/onDestroy from the manifest-protected original component.
 * No second exported service; private entry emits native SCREENSHOT_MSG_URI then COMPLETE. */
public final class SosService {
  private final Service service;
  private final SosFrontend frontend;
  private final Handler main=new Handler(Looper.getMainLooper());
  private final ExecutorService io=Executors.newSingleThreadExecutor();
  private final Messenger messenger=new Messenger(new Handler(Looper.getMainLooper(),this::handle));
  private final BroadcastReceiver stop=new BroadcastReceiver(){public void onReceive(Context c,Intent i){abort();}};
  private volatile Ticket active;
  private boolean dead,registered;
  public SosService(Service context,SosFrontend frontend){
    service=context;this.frontend=frontend;
    IntentFilter f=new IntentFilter();
    f.addAction(Intent.ACTION_SCREEN_OFF);f.addAction(Intent.ACTION_USER_SWITCHED);
    f.addAction(Intent.ACTION_MANAGED_PROFILE_UNAVAILABLE);f.addAction(Intent.ACTION_PROFILE_INACCESSIBLE);
    f.addAction(DevicePolicyManager.ACTION_DEVICE_POLICY_MANAGER_STATE_CHANGED);
    service.registerReceiver(stop,f,Context.RECEIVER_NOT_EXPORTED);registered=true;
  }
  public IBinder binder(){return messenger.getBinder();}
  public void unbind(){abort();}
  public void destroy(){dead=true;abort();if(registered){service.unregisterReceiver(stop);registered=false;}io.shutdown();}
  private static void send(Messenger peer,int what,Uri uri){try{peer.send(Message.obtain(null,what,uri));}catch(RemoteException ignored){}}
  private static void reply(Messenger peer,Uri result){send(peer,1,result);send(peer,2,null);}
  public static SosService region(android.app.Service owner) {
    return new SosService(owner,new SosCropFrontend());
  }
  public boolean busy(){return active!=null;}
  public boolean handle(Message m){
    if(m.replyTo==null)return true;
    // Protect Binder forwarding as well as the retained Android OEM TAKE_SCREEN_SHOT signature boundary.
    if(m.sendingUid!=android.os.Process.SYSTEM_UID) return true;
    if(m.what!=0||!(m.obj instanceof ScreenshotRequest)||dead||active!=null){reply(m.replyTo,null);return true;}
    final ScreenshotRequest request=(ScreenshotRequest)m.obj;
    final IBinder exactOwner=com.android.internal.util.R1ScreenshotOwnerProof.read(m);
    final int requestedUser=request.getUserId();
    if(exactOwner==null || requestedUser<0 || requestedUser!=service.getUserId()
         || request.getType()!=android.view.WindowManager.TAKE_SCREENSHOT_SELECTED_REGION
         || request.getSource()!=android.view.WindowManager.ScreenshotSource.SCREENSHOT_KEY_CHORD) {
       reply(m.replyTo,null);return true;
    }
    Ticket t=new Ticket(m.replyTo);active=t;
    try{t.peer.getBinder().linkToDeath(t,0);}catch(RemoteException gone){t.finish(null);return true;}
    main.postDelayed(t.expire,5500);
    try{io.execute(()->{
      try{
        if(!com.android.internal.util.R1ScreenshotOwnerProof.valid(
                exactOwner,requestedUser,service.getUserId())){t.finish(null);return;}
        SosNativeOwner.Captured p=SosNativeOwner.capture(service,request);
        if(p.getOwnerContext().getUserId()!=requestedUser
                || !com.android.internal.util.R1ScreenshotOwnerProof.valid(
                    exactOwner,requestedUser,service.getUserId())) {
            p.getPixels().recycle();t.finish(null);return;
        }
        main.post(()->{
          if(!t.alive()){p.getPixels().recycle();return;}
          SosCaptureSession s=new SosCaptureSession(p.getOwnerContext(),p.getFg(),p.getDisplay(),p.getTask(),p.getBounds(),p.getTarget(),p.getPixels(),t,io,main,exactOwner,requestedUser);
          t.session=s;
          if(!s.mayContinue()){s.cancel();return;}
          main.removeCallbacks(t.expire);main.postDelayed(t.expire,120000);
          if(!s.mayShowInteractive()||s.getOwner().getIdentifier()!=service.getUserId()){
            s.cancel();return;
          }
          try{if(frontend==null){s.cancel();return;}frontend.show(s,request,()->{
             if(!t.alive()||!s.mayShowInteractive()){t.abort();return;}
             send(t.peer,3,null);main.postDelayed(t.checkOverlay,400);
          });}
          catch(Exception|LinkageError|OutOfMemoryError rejected){s.cancel();}
        });
      }catch(Exception|LinkageError|OutOfMemoryError rejected){t.finish(null);}
    });}catch(RejectedExecutionException rejected){t.finish(null);}
    return true;
  }
  private void abort(){Ticket t=active;if(t!=null)t.abort();}
  private final class Ticket implements SosCaptureSession.Lease,IBinder.DeathRecipient{
    final Messenger peer;volatile boolean done;
    final Runnable expire=this::abort;
    final Runnable checkOverlay=new Runnable(){public void run(){
      if(!alive()||session==null)return;
      if(!session.mayShowInteractive()){abort();return;}
      main.postDelayed(this,400);
    }};
    volatile SosCaptureSession session;
    Ticket(Messenger peer){this.peer=peer;}
    public boolean alive(){return !done&&active==this;}
    public void binderDied(){main.post(this::abort);}
    void abort(){SosCaptureSession s=session;if(s==null){finish(null);return;}
      if(!s.cancelBeforeCommit()&&active==this&&frontend!=null){
        try{frontend.close();}catch(RuntimeException|LinkageError ignored){}
      }}
    public void finish(Uri uri){
      synchronized(this){if(done)return;done=true;}
      main.post(()->{
        main.removeCallbacks(expire);main.removeCallbacks(checkOverlay);
        try{peer.getBinder().unlinkToDeath(this,0);}catch(RuntimeException ignored){}
        if(active==this){if(frontend!=null)try{frontend.close();}catch(RuntimeException|LinkageError ignored){}active=null;}
        reply(peer,uri);
      });
    }
  }
}
