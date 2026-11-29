import android.util.AtomicFile;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.FileInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.regex.Pattern;

/** Use only in a system-owned per-user device-encrypted directory. */
final class AtomicHomeJournal implements Session.Store {
    private static final Pattern PACKAGE = Pattern.compile("[A-Za-z_][A-Za-z_0-9]*(\\.[A-Za-z_][A-Za-z_0-9]*)+");
    private final AtomicFile file;
    AtomicHomeJournal(File systemOwnedFile) { file=new AtomicFile(systemOwnedFile); }
    public String read() throws IOException {
        byte[] raw;
        try (FileInputStream in=file.openRead()) {
            ByteArrayOutputStream bytes=new ByteArrayOutputStream(64);
            for (int v; (v=in.read())!=-1;) {
                if(bytes.size()==255) throw new IOException("HOME journal too long");
                bytes.write(v);
            }
            raw=bytes.toByteArray();
        }
        catch(FileNotFoundException e) { if(file.exists()) throw e; return null; }
        if(raw.length==0) return null;
        String value=new String(raw,StandardCharsets.US_ASCII);
        if(raw.length>255 || !PACKAGE.matcher(value).matches()) throw new IOException("Invalid HOME journal");
        return value;
    }
    public void save(String previous) throws IOException {
        if(previous.length()>255 || !PACKAGE.matcher(previous).matches()) throw new IOException("Invalid HOME");
        write(previous.getBytes(StandardCharsets.US_ASCII));
    }
    public void clear() throws IOException { write(new byte[0]); }
    private void write(byte[] value) throws IOException {
        FileOutputStream out=file.startWrite();
        try {
            out.write(value);
            out.getFD().sync();

        } catch(IOException | RuntimeException e) {
            file.failWrite(out);
            throw e;
        }
        file.finishWrite(out);
        String check=read();
        if(!java.util.Objects.equals(check,value.length==0?null:new String(value,StandardCharsets.US_ASCII)))
            throw new IOException("HOME journal commit not verified");
    }
}
