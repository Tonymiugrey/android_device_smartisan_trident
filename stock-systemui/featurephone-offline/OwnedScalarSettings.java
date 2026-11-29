import java.io.IOException;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Objects;
/**
 * Reversible per-user scalar effects for the original feature mode. Mode journal and HOME role
 * must be coordinated by an outer privileged transaction, not independent UI callbacks.
 * These Settings providers have no CAS. Recheck at apply/restore; don't overwrite a known
 * external value. Caller must serialize and observe the owner's configuration.
 */
final class OwnedScalarSettings {
 enum Key { HAPTIC, SCREEN_TIMEOUT }
 interface Provider { String read(Key key)throws IOException; void write(Key key,String value)throws IOException; }
 interface Journal {
    Map<Key,String> load()throws IOException; // null: inactive; null map VALUE: key originally absent
    void save(Map<Key,String> previous)throws IOException;
    void clear()throws IOException;
 }
 private final Provider provider; private final Journal store;
 OwnedScalarSettings(Provider p,Journal j){provider=p;store=j;}
 static String target(Key key){switch(key){case HAPTIC:return "0";case SCREEN_TIMEOUT:return "15000";default:throw new AssertionError();}}
 boolean enter()throws IOException{
    if(store.load()!=null)return false;
    Map<Key,String> state=new LinkedHashMap<>();
    for(Key k:Key.values()) state.put(k,provider.read(k));
    Map<Key,String> armed=new LinkedHashMap<>();
    store.save(new LinkedHashMap<>(armed));
    try{
      for(Key k:Key.values()){
        String now=provider.read(k);if(!Objects.equals(now,state.get(k)))throw new IOException("external setting changed before apply: "+k);
        if(!Objects.equals(now,target(k))){
          armed.put(k,now);
          store.save(new LinkedHashMap<>(armed)); // write-ahead for this key only
          provider.write(k,target(k));
        }
        if(!Objects.equals(target(k),provider.read(k)))throw new IOException("apply unverified: "+k);
      }
      return true;
    }catch(IOException | RuntimeException e){try{restore();}catch(IOException | RuntimeException fail){e.addSuppressed(fail);}throw e;}
 }
 void restore()throws IOException{
    Map<Key,String> state=store.load();if(state==null)return;
    for(Key key:Key.values()){
      if(!state.containsKey(key))continue;
      String now=provider.read(key), prev=state.get(key);
      if(!Objects.equals(now,target(key)) || Objects.equals(now,prev))continue;
      provider.write(key,prev); // null restores an originally absent override.
      if(!Objects.equals(prev,provider.read(key))) throw new IOException("restore unverified: "+key);
    }
    store.clear();
 }
}
