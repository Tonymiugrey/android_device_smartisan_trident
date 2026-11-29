package com.smartisanos.screenrecorder.a15;

import android.content.Context;
import android.media.MediaCodec;
import android.media.MediaCodecInfo;
import android.media.MediaFormat;
import android.media.projection.MediaProjection;
import android.net.Uri;
import android.os.Handler;
import android.os.HandlerThread;
import android.os.Looper;
import android.view.Surface;
import java.io.IOException;
import java.nio.ByteBuffer;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;

/** Android 15 public AVC codec + writer, isolated to one approved handset capture generation. */
public final class DarwinPhoneEncoder {
    public interface Front {
        /** Must synchronously bind this exact surface through the already-approved native receipt. */
        boolean attach(DarwinPhoneEncoder owner, Surface input);
        void firstVideoSample(DarwinPhoneEncoder owner);
        void finished(DarwinPhoneEncoder owner, Uri published);
    }
    private static final int RUN=0, DRAIN=1, DISCARD=2;
    private final Context context;
    private final DarwinStagedVideo.Retention retained;
    private final Handler main;
    private final Front ui;
    private final MediaFormat configuration;
    private final AtomicInteger stop=new AtomicInteger(RUN);
    private final AtomicBoolean launched=new AtomicBoolean();
    private final AtomicBoolean coded=new AtomicBoolean();
    private final AtomicBoolean surfaceBound=new AtomicBoolean();
    private final AtomicBoolean done=new AtomicBoolean();
    private final AtomicBoolean firstPosted=new AtomicBoolean();
    private final AtomicBoolean terminalDelivered=new AtomicBoolean();
    private static final class Terminal { final Uri media; Terminal(Uri media){this.media=media;} }
    private volatile Terminal terminal;

    private volatile Handler queue;
    private HandlerThread thread;
    // These are worker-confined; main never waits for worker or touches raw codec.
    private MediaCodec codec;
    private Surface surface;
    private DarwinStagedVideo writer;
    private volatile DarwinAudioRecording audio;
    private boolean audioExpected;
    private boolean trackStarted, drainSent;
    private final Runnable boundedDrain=() -> complete(false);

    public DarwinPhoneEncoder(Context context, DarwinStagedVideo.Retention retained, Handler main, Front ui,
            int width, int height, float refreshHz, int quality) {
        if(context==null||retained==null||main==null||ui==null||main.getLooper()!=Looper.getMainLooper()
                || width<=0||height<=0||width>4096||height>4096||(width&1)!=0||(height&1)!=0
                || !Float.isFinite(refreshHz)||refreshHz<1||refreshHz>240 || (quality!=0&&quality!=1))
            throw new IllegalArgumentException("Invalid original frame profile");
        this.context=context;this.retained=retained;this.main=main;this.ui=ui;
        configuration=MediaFormat.createVideoFormat("video/avc",width,height);
        configuration.setInteger(MediaFormat.KEY_COLOR_FORMAT,
                MediaCodecInfo.CodecCapabilities.COLOR_FormatSurface);
        // Exact donor ScreenRecorder.initScreenCast phone AVC bitrate and interval.
        configuration.setInteger(MediaFormat.KEY_BIT_RATE,(quality==0?20:14)*1024*1024);
        configuration.setFloat(MediaFormat.KEY_FRAME_RATE,refreshHz);
        configuration.setInteger(MediaFormat.KEY_I_FRAME_INTERVAL,1);
    }
    public boolean start() {
        mainThread();
        if (!launched.compareAndSet(false,true)||stop.get()!=RUN) return false;
        thread=new HandlerThread("Darwin-Recorder-AVC") {
            @Override public void run() {
                try { super.run(); }
                finally { complete(false); }
            }
            @Override protected void onLooperPrepared() {
                queue=new Handler(getLooper());
                DarwinPhoneEncoder.this.prepare();
            }
        };
        try { thread.start(); return true; }
        catch(RuntimeException unavailable) { done.set(true);return false; }
    }

    /** Active stop uses real native EOS. Pending/no-frame sessions cannot publish empty files. */
    public void stop(boolean finishRecordedBytes) {
        mainThread();
        // Revocation reaches in-flight publication independently of codec terminal state.
        if(!finishRecordedBytes) stop.set(DISCARD);
        else stop.compareAndSet(RUN,DRAIN);
        DarwinAudioRecording recording = audio;
        if (recording != null) recording.stopInput();
        if(done.get())return;
        Handler worker=queue;
        if(worker!=null && !worker.post(this::onStopWorker)) {
            stop.set(DISCARD);
            HandlerThread current=thread;
            if(current!=null)current.quitSafely(); // Existing worker owns final release.
        }
    }

    public boolean startAudio(MediaProjection projection, boolean mic) {
        mainThread();
        Handler worker = queue;
        return worker != null && !done.get() && stop.get() == RUN && worker.post(() -> {
            audioExpected = true;
            if (done.get() || stop.get() != RUN) return;
            try {
                audio = DarwinAudioRecording.start(context, projection, mic);
                if (stop.get() != RUN) audio.stopInput();
            } catch (IOException | RuntimeException rejected) {
                complete(false);
            }
        });
    }
    private void prepare() {
        if(stop.get()!=RUN) {complete(false);return;}
        try {
            writer=DarwinStagedVideo.open(context,()->stop.get()!=DISCARD&&retained.ownsCommit());
            codec=MediaCodec.createEncoderByType("video/avc");
            codec.setCallback(callback,queue);
            codec.configure(configuration,null,null,MediaCodec.CONFIGURE_FLAG_ENCODE);
            surface=codec.createInputSurface();
            codec.start();
            final Surface input=surface;
            if(input==null||!input.isValid()||!main.post(() -> dispatchSurface(input))) {
                complete(false);return;
            }
            if(stop.get()!=RUN) onStopWorker();
        } catch(IOException | RuntimeException denied) { complete(false); }
    }
    private void dispatchSurface(Surface input) {
        mainThread();
        if(done.get()||stop.get()!=RUN) return;
        try {
            if(!ui.attach(this,input)) {stop(false);return;}
            surfaceBound.set(true);
            dispatchFirst();
        } catch(RuntimeException denied) {stop(false);}
    }
    private void dispatchFirst() {
        mainThread();
        if (done.get() || stop.get()!=RUN || !surfaceBound.get() || !coded.get()
                || !firstPosted.compareAndSet(false,true)) return;
        try { ui.firstVideoSample(this); }
        catch(RuntimeException rejected) {stop(false);}
    }
    private void onStopWorker() {
        if(done.get())return;
        int action=stop.get();
        if(action==RUN)return;
        if(action!=DRAIN||codec==null||!surfaceBound.get()) {complete(false);return;}
        if(drainSent)return;
        drainSent=true;
        try {
            codec.signalEndOfInputStream();
            if(!queue.postDelayed(boundedDrain,3000))complete(false);
        } catch(RuntimeException failed){complete(false);}
    }
    private final MediaCodec.Callback callback=new MediaCodec.Callback(){
        @Override public void onInputBufferAvailable(MediaCodec c,int index) {
            // Surface-input AVC encoder never feeds access through a ByteBuffer input.
        }
        @Override public void onOutputFormatChanged(MediaCodec c,MediaFormat format) {
            if(done.get()||c!=codec||writer==null)return;
            if(trackStarted){complete(false);return;}
            try { writer.startVideo(format); trackStarted=true; }
            catch(RuntimeException failed) {complete(false);}
        }
        @Override public void onError(MediaCodec c,MediaCodec.CodecException error) {
            if(c==codec)complete(false);
        }
        @Override public void onOutputBufferAvailable(MediaCodec c,int index,MediaCodec.BufferInfo info) {
            if(done.get()||c!=codec)return;
            boolean eos=(info.flags&MediaCodec.BUFFER_FLAG_END_OF_STREAM)!=0;
            boolean fatal=false;
            try {
                if(stop.get()==DISCARD) { fatal=true; }
                else if (info.size>0 && (info.flags&MediaCodec.BUFFER_FLAG_CODEC_CONFIG)==0) {
                    if(!trackStarted) throw new IllegalStateException("Native format not received");
                    ByteBuffer payload=c.getOutputBuffer(index);
                    if(payload==null)throw new IllegalStateException("No encoded frame");
                    if(writer.writeFromEncoder(payload,info)) {
                        coded.set(true);
                        if(!main.post(DarwinPhoneEncoder.this::dispatchFirst))fatal=true;
                    }
                }
            } catch(RuntimeException denied) {fatal=true;}
            finally {
                try {c.releaseOutputBuffer(index,false);}
                catch(RuntimeException alreadyInvalid) {fatal=true;}
            }
            if(fatal)complete(false);
            else if(eos)complete(drainSent && stop.get()==DRAIN);
        }
    };
    private void complete(boolean eof) {
        if(!done.compareAndSet(false,true))return;
        if(queue!=null)queue.removeCallbacks(boundedDrain);
        boolean codecClosed=true;
        if(codec!=null){
            try {codec.stop();} catch(RuntimeException failed) {codecClosed=false;}
            try {codec.release();} catch(RuntimeException failed) {codecClosed=false;}
            codec=null;
        }
        if(surface!=null) {
            try {surface.release();} catch(RuntimeException failed) {codecClosed=false;}
            surface=null;
        }
        Uri uri=null;
        if(writer!=null){
            try {
                if(eof && codecClosed && coded.get() && stop.get()!=DISCARD
                        && (!audioExpected || audio != null)) uri=writer.finishAndPublish(audio);
                else writer.close();
            } catch(IOException | RuntimeException invalid) {}
            writer=null;
        }
        if (audio != null) {
            audio.close();
            audio = null;
        }
        terminal=new Terminal(uri);
        // Caller polls this same generation while active/draining if the message is rejected.
        main.post(this::deliverTerminal);
        HandlerThread authority=thread;
        if(authority!=null)authority.quitSafely();
    }
    /** Same main owner fallback when the worker-to-main post did not enqueue or has not run. */
    public boolean deliverTerminal() {
        mainThread();
        Terminal result=terminal;
        if(result==null)return false;
        if(terminalDelivered.compareAndSet(false,true)) {
            // When stop won before commit, URI is null. Never delete a clip already committed.
            try{ui.finished(this, stop.get()==DISCARD ? null : result.media);}
            catch(RuntimeException rejected){}
        }
        return true;
    }
    private static void mainThread() {
        if(Looper.myLooper()!=Looper.getMainLooper())throw new IllegalStateException();
    }
}
