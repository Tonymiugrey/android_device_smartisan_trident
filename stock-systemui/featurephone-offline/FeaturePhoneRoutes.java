package com.smartisanos.powersaving.launcher;
import android.app.Activity;
import android.app.ActivityOptions;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.pm.ActivityInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.provider.Telephony;
import android.telecom.TelecomManager;
public final class FeaturePhoneRoutes {
    private FeaturePhoneRoutes(){}
    public static String owner(Context c, boolean phone) {
        try {
            if (!phone) return Telephony.Sms.getDefaultSmsPackage(c);
            TelecomManager t=c.getSystemService(TelecomManager.class);
            return t==null?null:t.getDefaultDialerPackage();
        } catch(SecurityException | IllegalStateException e) {return null;}
    }
    public static void launch(Activity a, boolean phone) {
        try {
            String pkg=owner(a,phone);
            if(pkg==null||pkg.isEmpty()) return;
            Intent i=phone?new Intent(Intent.ACTION_DIAL):new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_APP_MESSAGING);
            i.setPackage(pkg);
            PackageManager pm=a.getPackageManager();
            ResolveInfo r=pm.resolveActivity(i,PackageManager.MATCH_DEFAULT_ONLY);
            if(!phone && r==null) {
                i=pm.getLaunchIntentForPackage(pkg);
                if(i==null)return;
                r=pm.resolveActivity(i,0);
            }
            ActivityInfo target=r==null?null:r.activityInfo;
            if(target==null||!target.exported||!pkg.equals(target.packageName)
              || (target.permission!=null && a.checkSelfPermission(target.permission)!=PackageManager.PERMISSION_GRANTED)
              || !pkg.equals(owner(a,phone)))return;
            i.setClassName(pkg,target.name).setFlags(0x10200000);
            a.startActivity(i,ActivityOptions.makeCustomAnimation(a,0x7f040000,0x7f040001).toBundle());
        } catch(SecurityException | ActivityNotFoundException | IllegalStateException e) {
            // A role or component can disappear between resolution and dispatch.
        }
    }
}
