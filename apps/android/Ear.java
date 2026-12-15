package com.arlotechnologies.ares;

import android.app.*;
import android.content.*;
import android.media.*;
import android.os.*;
import android.provider.Settings;
import android.view.*;
import android.widget.*;
import android.graphics.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.util.regex.*;

public class Ear extends Service {
    static volatile Ear active;
    volatile boolean running=true, once, handsFree;
    volatile long until, muted;
    volatile String language="en";
    final Handler ui=new Handler(Looper.getMainLooper());
    private View bubble;
    private TextView label;
    private static native byte[] decode(String path,short[] data,int n,String lang);
    public IBinder onBind(Intent i){return null;}
    public int onStartCommand(Intent intent,int flags,int id){
        if(intent==null || "stop".equals(intent.getAction())){
            stopSelf();
            return START_NOT_STICKY;
        }
        language=intent.getStringExtra("lang");
        handsFree|=intent.getBooleanExtra("wake",false);
        once=!intent.getBooleanExtra("wake",false);
        until=SystemClock.elapsedRealtime()+12000;
        NotificationManager manager=getSystemService(NotificationManager.class);
        manager.createNotificationChannel(new NotificationChannel("voice","Voice listening",NotificationManager.IMPORTANCE_LOW));
        PendingIntent stop=PendingIntent.getService(this,1,new Intent(this,Ear.class).setAction("stop"),PendingIntent.FLAG_IMMUTABLE);
        Notification note=new Notification.Builder(this,"voice").setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle(handsFree?"Listening for Hey ARES":"Listening offline")
            .setContentIntent(PendingIntent.getActivity(this,0,new Intent(this,Main.class),PendingIntent.FLAG_IMMUTABLE))
            .setOngoing(true).addAction(android.R.drawable.ic_delete,"Stop",stop).build();
        startForeground(42,note);
        if(active!=this){
            active=this;
            if(Main.host!=null)Main.host.emit("wakeState",handsFree?"on":"off");
            new Thread(this::capture,"ares-local").start();
        }
        if(once) caption("Listening");
        return START_NOT_STICKY;
    }
    final Runnable hide=()->{
        if(bubble!=null)getSystemService(WindowManager.class).removeView(bubble);
        bubble=null;
    };
    void caption(String text){
        ui.post(()->{
            if(!running||!Settings.canDrawOverlays(this))return;
            if(bubble==null){
                float d=getResources().getDisplayMetrics().density;
                LinearLayout row=new LinearLayout(this);
                row.setGravity(Gravity.CENTER_VERTICAL);
                row.setBackgroundColor(0xee111224);
                View particles=new View(this){
                    final Paint p=new Paint(Paint.ANTI_ALIAS_FLAG);
                    protected void onDraw(Canvas c){
                        float r=getWidth()/2f;
                        for(int i=0;i<160;i++){
                            double y=1-2*(i+.5)/160,a=i*2.399963+SystemClock.uptimeMillis()*.002;
                            p.setColor(0xffffbd80);
                            p.setAlpha((int)(150+100*Math.sin(a)));
                            c.drawCircle(r+(float)(Math.sqrt(1-y*y)*Math.cos(a)*r*.76),r+(float)y*r*.76f,d,p);
                        }
                        postInvalidateDelayed(48);
                    }
                };
                row.addView(particles,(int)(40*d),(int)(40*d));
                label=new TextView(this);
                label.setTextColor(Color.WHITE);
                label.setMaxWidth((int)(238*d));
                label.setMaxLines(2);
                label.setPadding(0,6,24,6);
                row.addView(label);
                WindowManager.LayoutParams params=new WindowManager.LayoutParams(-2,-2,2038,
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE|WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE,PixelFormat.TRANSLUCENT);
                params.gravity=Gravity.TOP|Gravity.CENTER_HORIZONTAL;
                params.y=(int)(12*d);
                try{getSystemService(WindowManager.class).addView(row,params);bubble=row;}
                catch(RuntimeException e){return;}
            }
            label.setText(text);
            ui.removeCallbacks(hide);
            ui.postDelayed(hide,5000);
        });
    }
    void capture(){
        AudioRecord mic=null;
        try{
            System.loadLibrary("offline");
            File model=new File(getFilesDir(),"tiny.bin");
            long size;
            try(android.content.res.AssetFileDescriptor fd=getAssets().openFd("tiny.bin")){size=fd.getLength();}
            if(model.length()!=size){
                try(InputStream in=getAssets().open("tiny.bin");OutputStream out=new FileOutputStream(model)){
                    byte[] b=new byte[65536];
                    for(int n;(n=in.read(b))>0;)out.write(b,0,n);
                }
            }
            Pattern wake=Pattern.compile("^(?:hey|hi|okay|ok)[, ]+(?:ares|aries|airies|eris|aris|aires|ayres)\\b[ ,.!?]*",Pattern.CASE_INSENSITIVE);
            mic=new AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION,16000,16,2,
                Math.max(8192,AudioRecord.getMinBufferSize(16000,16,2)));
            short[] samples=new short[16000*20];
            int pos=0,quiet=0;
            mic.startRecording();
            while(running){
                int n=mic.read(samples,pos,800);
                if(n<=0)throw new IOException();
                Main host=Main.host;
                if(host==null)break;
                long now=SystemClock.elapsedRealtime();
                if(once&&pos==0&&now>until){
                    host.emit("cancel","");
                    once=false;
                    if(!handsFree)break;
                }
                if(now<muted||host.voice.isSpeaking()||getSystemService(KeyguardManager.class).isDeviceLocked()){
                    pos=0;continue;
                }
                long power=0;
                for(int i=pos;i<pos+n;i++)power+=(long)samples[i]*samples[i];
                boolean silent=power/n<115600;
                if(pos==0&&silent)continue;
                quiet=silent?quiet+n:0;
                pos+=n;
                if(quiet<12000&&pos+800<=samples.length)continue;
                int length=pos;
                pos=0;
                if(length-quiet<2400)continue;
                mic.stop();
                byte[] result=decode(model.getPath(),samples,length,language);
                if(!running)break;
                if(getSystemService(KeyguardManager.class).isDeviceLocked()){mic.startRecording();continue;}
                if(result==null)throw new IOException();
                String words=new String(result,StandardCharsets.UTF_8).trim();
                Matcher match=wake.matcher(words);
                if(match.find()||once){
                    words=match.replaceFirst("").trim();
                    if(words.isEmpty()){
                        once=true;until=SystemClock.elapsedRealtime()+10000;
                        caption("Listening");
                        host.emit("ready","");
                    }else{
                        caption(words);
                        once=false;
                        host.emit("heard",words);
                        if(!handsFree)break;
                    }
                }
                mic.startRecording();
            }
        }catch(Exception|LinkageError e){
            if(Main.host!=null)Main.host.emit("error","Offline microphone unavailable. Try Android speech in Settings.");
        }finally{
            if(mic!=null)mic.release();
            stopSelf();
        }
    }
    public void onDestroy(){
        running=false;
        if(active==this)active=null;
        hide.run();
        if(Main.host!=null)Main.host.emit("wakeState","off");
        super.onDestroy();
    }
}
