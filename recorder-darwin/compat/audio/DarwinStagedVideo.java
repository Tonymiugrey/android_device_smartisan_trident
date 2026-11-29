package com.smartisanos.screenrecorder.a15;

import android.content.ContentResolver;
import android.content.ContentValues;
import android.content.Context;
import android.media.MediaCodec;
import android.media.MediaExtractor;
import android.media.MediaFormat;
import android.media.MediaMuxer;
import android.net.Uri;
import android.os.Environment;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.os.UserManager;
import android.provider.MediaStore;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.ByteBuffer;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.text.SimpleDateFormat;
import java.util.Date;
import java.util.Locale;

/** Owned Android 15 mux/verify/publish transaction. Instantiate on the actual writer thread. */
public final class DarwinStagedVideo implements AutoCloseable {
    public interface Retention {
        /** This exact authorized capture may keep its own already-recorded bytes. */
        boolean ownsCommit();
    }
    private static final int MAX_READ_SAMPLE = 16 * 1024 * 1024;
    private static final int PREPARED=0,WRITING=1,TERMINAL=2;
    private final Context context;
    private final Retention retention;
    private final Thread writer=Thread.currentThread();
    private final File file;
    private ParcelFileDescriptor stagedFd;
    private MediaMuxer muxer;
    private int state=PREPARED, videoTrack=-1;
    private boolean wroteFirst;
    private boolean writerFailed;
    private long sampleTime=-1;
    private long firstVideoTimeUs;

    private DarwinStagedVideo(Context context, Retention retention, File file,
            ParcelFileDescriptor descriptor, MediaMuxer muxer) {
        this.context=context;this.retention=retention;this.file=file;
        this.stagedFd=descriptor;this.muxer=muxer;
    }
    public static DarwinStagedVideo open(Context context, Retention capture) throws IOException {
        if(Looper.myLooper()==Looper.getMainLooper() || !current(context,capture))
            throw new IllegalStateException("Owned writer required");
        File cache=context.getCacheDir().getCanonicalFile();
        if(!cache.isDirectory()) throw new IOException("No private cache");
        File f=File.createTempFile("darwin-clip-",".mp4",cache);
        ParcelFileDescriptor fd=null;
        try {
            fd=ParcelFileDescriptor.open(f,ParcelFileDescriptor.MODE_READ_WRITE);
            MediaMuxer muxer=new MediaMuxer(fd.getFileDescriptor(),MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4);
            return new DarwinStagedVideo(context,capture,f,fd,muxer);
        } catch(IOException | RuntimeException failure) {
            if(fd!=null) try { fd.close(); } catch(IOException | RuntimeException ignored) {}
            f.delete();
            throw failure;
        }
    }
    public void startVideo(MediaFormat actualOutputFormat) {
        thread();
        if(state!=PREPARED || actualOutputFormat==null || !current(context,retention))
            throw new IllegalStateException("Writer not ready");
        String mime=actualOutputFormat.getString(MediaFormat.KEY_MIME);
        if(!"video/avc".equals(mime)) throw new IllegalArgumentException("Expected Darwin AVC output");
        try {
            videoTrack=muxer.addTrack(actualOutputFormat);
            if(videoTrack<0) throw new IllegalStateException("Missing muxer track");
            muxer.start();
            state=WRITING;
        } catch(RuntimeException problem) {
            writerFailed=true;
            throw problem;
        }
    }
    /** First-frame indication is true only after the writer accepts a real keyed data sample. */
    public boolean writeFromEncoder(ByteBuffer data, MediaCodec.BufferInfo info) {
        thread();
        if(state!=WRITING || writerFailed || data==null || info==null)
            throw new IllegalStateException("Writer not active");
        if ((info.flags & MediaCodec.BUFFER_FLAG_CODEC_CONFIG)!=0 || info.size==0) return false;
        if (info.offset<0 || info.size<0 || info.offset>(data.limit()-info.size)
                || info.presentationTimeUs<0 || info.presentationTimeUs<sampleTime) {
            writerFailed=true;
            throw new IllegalArgumentException("Invalid encoder sample");
        }
        final boolean key=(info.flags & MediaCodec.BUFFER_FLAG_KEY_FRAME)!=0;
        if(!wroteFirst && !key) return false;
        try { muxer.writeSampleData(videoTrack,data,info); }
        catch(RuntimeException failure) { writerFailed=true; throw failure; }
        sampleTime=info.presentationTimeUs;
        if(wroteFirst) return false;
        wroteFirst=true;
        firstVideoTimeUs=info.presentationTimeUs;
        return true;
    }
    /** Real muxer stop/release/descriptor close and readable key sample, never old stop boolean. */
    public Uri finishAndPublish(DarwinAudioRecording audio) throws IOException {
        thread();
        if(state==TERMINAL) return null;
        final boolean canFinish=state==WRITING && wroteFirst && !writerFailed;
        state=TERMINAL;
        try {
            boolean finalized=closeWriter(true);
            if(!canFinish || !finalized || !current(context,retention) || !canReadVideo()) return null;
            if (audio != null) {
                audio.finishInto(file, firstVideoTimeUs, () -> current(context, retention));
            }
            return publish();
        } finally { file.delete(); }
    }
    @Override public void close() {
        thread();
        if(state==TERMINAL) return;
        state=TERMINAL;
        closeWriter(false);
        file.delete();
    }
    private boolean closeWriter(boolean complete) {
        boolean ok=true;
        if(muxer!=null) {
            if(complete) try { muxer.stop(); } catch(RuntimeException failed){ok=false;}
            try { muxer.release(); } catch(RuntimeException failed){ok=false;}
            muxer=null;
        } else ok=false;
        if(stagedFd!=null) {
            try { stagedFd.close(); } catch(IOException | RuntimeException failed){ok=false;}
            stagedFd=null;
        } else ok=false;
        return ok;
    }
    private boolean canReadVideo() throws IOException {
        if (!file.isFile() || file.length()<=0) return false;
        MediaExtractor ex=new MediaExtractor();
        try (FileInputStream src=new FileInputStream(file)) {
            ex.setDataSource(src.getFD());
            for(int i=0;i<ex.getTrackCount();i++) {
                String mime=ex.getTrackFormat(i).getString(MediaFormat.KEY_MIME);
                if(!"video/avc".equals(mime)) continue;
                ex.selectTrack(i);
                long size=ex.getSampleSize();
                if(size<=0 || size>MAX_READ_SAMPLE || ex.getSampleTime()<0
                        || (ex.getSampleFlags()&MediaExtractor.SAMPLE_FLAG_SYNC)==0) return false;
                return ex.readSampleData(ByteBuffer.allocate((int)size),0)==size;
            }
            return false;
        } catch(RuntimeException unreadable){return false;}
        finally { ex.release(); }
    }
    private Uri publish() throws IOException {
        if(!current(context,retention)) return null;
        long length=file.length();
        ContentResolver store=context.getContentResolver();
        ContentValues v=new ContentValues();
        String name="Screenrecord-"+new SimpleDateFormat("yyyy-MM-dd-HH-mm-ss-SSS",Locale.ROOT)
                .format(new Date())+".mp4";
        v.put(MediaStore.Video.Media.DISPLAY_NAME,name);
        v.put(MediaStore.Video.Media.MIME_TYPE,"video/mp4");
        v.put(MediaStore.Video.Media.RELATIVE_PATH,Environment.DIRECTORY_MOVIES+"/ScreenRecorder");
        v.put(MediaStore.Video.Media.IS_PENDING,1);
        Uri dst=store.insert(MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY),v);
        if(dst==null) return null;
        boolean commitInvoked=false;
        try {
            if(length<=0 || !current(context,retention)) return null;
            MessageDigest privateDigest=sha256();
            try (FileInputStream in=new FileInputStream(file)) {
                ParcelFileDescriptor target=store.openFileDescriptor(dst,"w");
                if(target==null) throw new IOException("Missing MediaStore writer");
                try (OutputStream out=new ParcelFileDescriptor.AutoCloseOutputStream(target)){
                    byte[] bytes=new byte[128*1024]; long copied=0; int n;
                    while((n=in.read(bytes))!=-1) {
                        if(!current(context,retention) || n>length-copied) return null;
                        out.write(bytes,0,n);
                        privateDigest.update(bytes,0,n);
                        copied+=n;
                    }
                    if(copied!=length) return null;
                    out.flush();
                }
            }
            ParcelFileDescriptor reopened=store.openFileDescriptor(dst,"r");
            if(reopened==null)return null;
            try(InputStream in=new ParcelFileDescriptor.AutoCloseInputStream(reopened)){
                if(reopened.getStatSize()!=length) return null;
                MessageDigest actual=sha256();
                byte[] bytes=new byte[128*1024]; long seen=0; int n;
                while((n=in.read(bytes))!=-1){
                    if(!current(context,retention)||n>length-seen)return null;
                    actual.update(bytes,0,n);
                    seen+=n;
                }
                if(seen!=length||!MessageDigest.isEqual(privateDigest.digest(),actual.digest()))
                    return null;
            }
            if(!current(context,retention)) return null;
            ContentValues visible=new ContentValues();
            visible.put(MediaStore.Video.Media.IS_PENDING,0);
            // Once sent, any non-success/exception can be an uncertain provider result. Keep
            // this exact row for later reconciliation; MediaProvider's delete is not atomic.
            commitInvoked=true;
            if(store.update(dst,visible,MediaStore.Video.Media.IS_PENDING+"=?",new String[]{"1"})!=1)
                return null;
            return dst;
        } finally {
            if(!commitInvoked) try {
                // Only before this authorized owner ever sent a publish request.
                store.delete(dst,MediaStore.Video.Media.IS_PENDING+"=?",new String[]{"1"});
            } catch(RuntimeException uncertain) { /* remain an inaccessible pending row */ }
        }
    }
    private static MessageDigest sha256() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch(NoSuchAlgorithmException required) { throw new IllegalStateException(required); }
    }
    private void thread() {
        if(Thread.currentThread()!=writer) throw new IllegalStateException("Writer moved");
    }
    private static boolean current(Context context, Retention capture) {
        if(context==null||capture==null) return false;
        try {
            UserManager u=context.getSystemService(UserManager.class);
            return u!=null&&u.isUserUnlocked()&&u.isUserForeground()&&capture.ownsCommit();
        } catch(RuntimeException denied) { return false; }
    }
}
