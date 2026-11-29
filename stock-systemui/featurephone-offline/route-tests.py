from pathlib import Path
import subprocess,xml.etree.ElementTree as ET
root=Path('fixtures')
def put(file,text):
 p=root/(file+'.java');p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
put('android/content/Context','package android.content; import android.content.pm.*; public abstract class Context{public abstract <T> T getSystemService(Class<T> cls);public abstract PackageManager getPackageManager(); public abstract int checkSelfPermission(String name);}')
put('android/app/Activity','package android.app; import android.content.*; public abstract class Activity extends Context{public abstract void startActivity(Intent i,Object b);}')
put('android/app/ActivityOptions','package android.app; public class ActivityOptions{ public static ActivityOptions makeCustomAnimation(Activity a,int x,int y){if(x!=0x7f040000||y!=0x7f040001)throw new AssertionError();return new ActivityOptions();}public Object toBundle(){return this;} }')
put('android/content/Intent','package android.content; public class Intent{public static final String ACTION_DIAL="android.intent.action.DIAL",ACTION_MAIN="android.intent.action.MAIN",CATEGORY_APP_MESSAGING="android.intent.category.APP_MESSAGING"; public String a,c,p,n;public int flags; public Intent(String a){this.a=a;}public Intent addCategory(String x){c=x;return this;}public Intent setPackage(String x){p=x;return this;}public Intent setClassName(String x,String y){p=x;n=y;return this;}public Intent setFlags(int x){flags=x;return this;}}')
put('android/content/ActivityNotFoundException','package android.content; public class ActivityNotFoundException extends RuntimeException{}')
put('android/content/pm/PackageManager','package android.content.pm; import android.content.Intent;public abstract class PackageManager{public static final int MATCH_DEFAULT_ONLY=65536,PERMISSION_GRANTED=0; public abstract ResolveInfo resolveActivity(Intent i,int f);public abstract Intent getLaunchIntentForPackage(String pkg);}')
put('android/content/pm/ResolveInfo','package android.content.pm;public class ResolveInfo{public ActivityInfo activityInfo;}')
put('android/content/pm/ActivityInfo','package android.content.pm;public class ActivityInfo{public boolean exported;public String packageName,name,permission;}')
put('android/provider/Telephony','package android.provider; import android.content.Context; public class Telephony{public static class Sms{public static String pkg;public static String getDefaultSmsPackage(Context c){return pkg;}}}')
put('android/telecom/TelecomManager','package android.telecom;public class TelecomManager{public String pkg;public String getDefaultDialerPackage(){return pkg;}}')
put('RouteTest', '''import android.app.*;import android.content.*;import android.content.pm.*;import android.provider.Telephony;import android.telecom.TelecomManager;import com.smartisanos.powersaving.launcher.FeaturePhoneRoutes;
class RouteTest extends Activity{
 int calls, queries; String target="dial.pkg";boolean exported=true,permit=true,noDefault,missing,flip,deniedAtLaunch;String required;Intent launched;
 TelecomManager tel=new TelecomManager();
 public <T>T getSystemService(Class<T> x){return x.cast(tel);}
 public int checkSelfPermission(String s){return permit?0:-1;}
 public PackageManager getPackageManager(){return new PackageManager(){
 public ResolveInfo resolveActivity(Intent i,int f){queries++; if(flip)tel.pkg="changed.pkg"; if(missing||(noDefault&&f!=0))return null;
 ResolveInfo r=new ResolveInfo();r.activityInfo=new ActivityInfo();r.activityInfo.name="entry";r.activityInfo.packageName=target;r.activityInfo.exported=exported;r.activityInfo.permission=required;return r;}
 public Intent getLaunchIntentForPackage(String p){return new Intent(Intent.ACTION_MAIN).setPackage(p);}
 };}
 public void startActivity(Intent i,Object b){if(deniedAtLaunch)throw new SecurityException();calls++;launched=i;}
 static RouteTest mk(){RouteTest a=new RouteTest();a.tel.pkg="dial.pkg";Telephony.Sms.pkg="sms.pkg";return a;}
 static void click(RouteTest a,boolean p){FeaturePhoneRoutes.launch(a,p);}
 public static void main(String[] z){ RouteTest a=mk();click(a,true);assert a.calls==1&&a.launched.a.equals(Intent.ACTION_DIAL)&&a.launched.p.equals("dial.pkg")&&a.launched.flags==0x10200000;
 a=mk();a.target="sms.pkg";click(a,false);assert a.calls==1&&a.launched.c.equals(Intent.CATEGORY_APP_MESSAGING);
 a=mk();a.target="sms.pkg";a.noDefault=true;click(a,false);assert a.calls==1&&a.queries==2;
 a=mk();a.tel.pkg=null;click(a,true);assert a.calls==0&&a.queries==0;
 a=mk();a.target="other.pkg";click(a,true);assert a.calls==0;
 a=mk();a.required="forbidden";a.permit=false;click(a,true);assert a.calls==0;
 a=mk();a.flip=true;click(a,true);assert a.calls==0;
 a=mk();a.exported=false;click(a,true);assert a.calls==0;
 a=mk();a.missing=true;click(a,true);assert a.calls==0&&a.queries==1;
 a=mk();a.deniedAtLaunch=true;click(a,true);assert a.calls==0;
 System.out.println("PASS 10 route cases against executing helper (stub platform); no call, permission or role changes.");}
}''')
subprocess.run(['javac','--release','8','-d','route-test-classes','FeaturePhoneRoutes.java']+[str(p) for p in root.rglob('*.java')],check=True)
subprocess.run(['java','-ea','-cp','route-test-classes','RouteTest'],check=True)
import os
base=Path(os.environ['SMARTISAN_ROOT'])/'sources/lineage-22.2/packages/apps'
n='{http://schemas.android.com/apk/res/android}name'
for app,actions,cats in [('Messaging',{'android.intent.action.MAIN'},{'android.intent.category.DEFAULT','android.intent.category.APP_MESSAGING'}),('Dialer',{'android.intent.action.DIAL'},{'android.intent.category.DEFAULT'})]:
 m=ET.parse(base/app/'AndroidManifest.xml')
 assert any(actions<={k.get(n) for k in f.findall('action')} and cats<={k.get(n) for k in f.findall('category')} and f.find('data') is None for f in m.findall('.//activity/intent-filter'))
print('PASS both actual LOS target app manifests expose expected matching filters.')
