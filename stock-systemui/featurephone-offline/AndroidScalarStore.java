import android.content.Context;
import android.os.UserHandle;
import android.provider.Settings;
import android.util.AtomicFile;
import java.io.*;
import java.util.*;
/** Local privileged owner context only, separate system DE journal; never an exported endpoint. */
final class AndroidScalarStore implements OwnedScalarSettings.Provider, OwnedScalarSettings.Journal {
 final Context owner;final AtomicFile file;
 AndroidScalarStore(Context c,File systemOwnedPerUserFile) {
   if(c.getUserId()!=UserHandle.USER_SYSTEM)throw new IllegalArgumentException("owner only");
   owner=c;file=new AtomicFile(systemOwnedPerUserFile);
 }
 private String name(OwnedScalarSettings.Key k){
    switch(k){case HAPTIC:return Settings.System.HAPTIC_FEEDBACK_ENABLED;case SCREEN_TIMEOUT:return Settings.System.SCREEN_OFF_TIMEOUT;default:throw new AssertionError();}
 }
 public String read(OwnedScalarSettings.Key k){return Settings.System.getString(owner.getContentResolver(),name(k));}
 public void write(OwnedScalarSettings.Key k,String value)throws IOException{
   if(!Settings.System.putString(owner.getContentResolver(),name(k),value))throw new IOException("SettingsProvider rejected "+k);
 }
 public Map<OwnedScalarSettings.Key,String> load()throws IOException{
   try(DataInputStream in=new DataInputStream(file.openRead())){
    if(in.readInt()!=0x52465331)throw new IOException("bad scalar journal header");
    int count=in.readUnsignedByte();if(count>OwnedScalarSettings.Key.values().length)throw new IOException("bad count");
    Map<OwnedScalarSettings.Key,String> map=new LinkedHashMap<>();
    for(int n=0;n<count;n++){
      int id=in.readUnsignedByte();
      if(id>=OwnedScalarSettings.Key.values().length)throw new IOException("bad key");
      OwnedScalarSettings.Key key=OwnedScalarSettings.Key.values()[id];if(map.containsKey(key))throw new IOException("repeated key");
      int tag=in.readUnsignedByte();if(tag>1)throw new IOException("bad scalar tag");
      String v=tag==0?null:in.readUTF();
      if(v!=null && !v.matches("-?[0-9]{1,19}"))throw new IOException("bad scalar");
      map.put(key,v);
    }
    if(in.read()!=-1)throw new IOException("nonempty remainder");
    return map;
   }catch(FileNotFoundException e){if(file.exists())throw e;return null;}
 }
 public void save(Map<OwnedScalarSettings.Key,String> previous)throws IOException{
   ByteArrayOutputStream b=new ByteArrayOutputStream(80);
   try(DataOutputStream out=new DataOutputStream(b)){
    out.writeInt(0x52465331);out.writeByte(previous.size());
    for(Map.Entry<OwnedScalarSettings.Key,String> e:previous.entrySet()){
     String v=e.getValue();
     if(v!=null&&!v.matches("-?[0-9]{1,19}"))throw new IOException("invalid previous value");
     out.writeByte(e.getKey().ordinal());out.writeByte(v==null?0:1);if(v!=null)out.writeUTF(v);
    }
   }
   FileOutputStream out=file.startWrite();
   try{out.write(b.toByteArray());out.getFD().sync();}catch(IOException | RuntimeException e){file.failWrite(out);throw e;}
   file.finishWrite(out);if(!previous.equals(load()))throw new IOException("scalar journal write not verified");
 }
 public void clear() throws IOException{file.delete();if(file.exists())throw new IOException("scalar journal clear not verified");}
}
