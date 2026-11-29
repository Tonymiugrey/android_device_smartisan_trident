import android.app.ActivityManager;
import android.app.KeyguardManager;
import android.app.role.RoleManager;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.os.Handler;
import android.os.Looper;
import android.os.UserHandle;
import android.os.UserManager;
import java.util.List;
import java.util.function.Consumer;
/** Bind to owner-only system-server context and one handler. No raw transaction or permission grants. */
final class AndroidOwnerHomeRoles implements AsyncHomeSession.Roles {
    final Context c; final Handler h; final RoleManager rm; final PackageManager pm;
    AndroidOwnerHomeRoles(Context owner,Handler handler) {
        if(owner.getUserId()!=UserHandle.USER_SYSTEM) throw new IllegalArgumentException("owner context only");
        c=owner;h=handler;pm=c.getPackageManager();rm=c.getSystemService(RoleManager.class);
    }
    private void thread(){if(Looper.myLooper()!=h.getLooper())throw new IllegalStateException("handler only");}
    public String current(){
        thread();
        List<String> holders=rm.getRoleHoldersAsUser(RoleManager.ROLE_HOME, UserHandle.SYSTEM);
        if(holders.size()!=1)return null;
        String pkg=holders.get(0);
        Intent i=new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME);
        ResolveInfo r=pm.resolveActivity(i,PackageManager.MATCH_DEFAULT_ONLY);
        return r!=null && r.activityInfo!=null && pkg.equals(r.activityInfo.packageName) ? pkg :null;
    }
    public boolean eligible(String pkg){
        thread();
        if(pkg==null || pkg.isEmpty() || !rm.isRoleAvailable(RoleManager.ROLE_HOME))return false;
        Intent i=new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_HOME).setPackage(pkg);
        for(ResolveInfo r:pm.queryIntentActivities(i,PackageManager.MATCH_DEFAULT_ONLY)){
            if(r.activityInfo!=null&&r.activityInfo.exported&&pkg.equals(r.activityInfo.packageName))return true;
        }
        return false;
    }
    public boolean ownerCanEnter(){
        thread();
        KeyguardManager k=c.getSystemService(KeyguardManager.class);
        UserManager u=c.getSystemService(UserManager.class);
        return ActivityManager.getCurrentUser()==UserHandle.USER_SYSTEM && k!=null && !k.isKeyguardLocked()
            && u!=null && u.isUserUnlocked() && rm.isRoleAvailable(RoleManager.ROLE_HOME);
    }
    public boolean recordingAllowsCommit(){thread();return com.smartisanos.r1.featurephone.FeaturePhoneRecordGate.canEnterForOwner(c,UserHandle.USER_SYSTEM);}
    public void assign(String pkg,Consumer<Boolean> done){
        thread();
        if(!eligible(pkg)){done.accept(false);return;}
        rm.addRoleHolderAsUser(RoleManager.ROLE_HOME,pkg,0,UserHandle.SYSTEM,command->{
            if(!h.post(command)) throw new java.util.concurrent.RejectedExecutionException("role looper stopped");
        },done);
    }
}
