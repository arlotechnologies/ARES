package com.arlotechnologies.ares;

import android.app.Activity;
import android.os.*;
import android.content.*;
import android.content.pm.*;
import android.provider.*;
import android.net.Uri;
import android.webkit.*;
import android.speech.*;
import android.speech.tts.TextToSpeech;
import android.security.keystore.*;
import android.util.Base64;
import android.view.*;
import android.media.AudioManager;
import java.io.*;
import java.net.*;
import java.security.KeyStore;
import java.util.*;
import javax.crypto.*;
import javax.crypto.spec.GCMParameterSpec;
import org.json.*;

public class Main extends Activity {
    static volatile Main host;
    WebView web;
    boolean waitingWake;
    String waitingLanguage;
    void startEar(boolean wake,String lang){
        if(checkSelfPermission("android.permission.RECORD_AUDIO")!=0){
            waitingWake=wake;
            waitingLanguage=lang;
            requestPermissions(new String[]{"android.permission.RECORD_AUDIO"},51);
            return;
        }
        try{
            startForegroundService(new Intent(this,Ear.class).putExtra("wake",wake).putExtra("lang",lang.split("-")[0]));
        }catch(Exception e){emit("error","Open ARES and try again.");}
    }
    public void onRequestPermissionsResult(int code,String[] permissions,int[] results){
        super.onRequestPermissionsResult(code,permissions,results);
        if(code==51){
            if(results.length>0&&results[0]==0)startEar(waitingWake,waitingLanguage);
            else emit("error","Microphone permission required.");
        }
    }
    TextToSpeech voice;
    boolean ready;
    JSONObject providers;
    SharedPreferences prefs;
    static final String ORIGIN = "https://ares.invalid/";
    static final String KEY = "ares-api";

    public void onCreate(Bundle state) {
        super.onCreate(state);
        host=this;
        prefs = getSharedPreferences("credentials", MODE_PRIVATE);
        try {
            providers = new JSONObject(read(getAssets().open("config.json"))).getJSONObject("providers");
        } catch(Exception e) { throw new IllegalStateException(e); }
        voice = new TextToSpeech(this, status -> ready = status == TextToSpeech.SUCCESS);
        web = new WebView(this);
        web.setWebChromeClient(new WebChromeClient());
        web.setOnApplyWindowInsetsListener((v,i) -> {
            v.setPadding(i.getSystemWindowInsetLeft(), i.getSystemWindowInsetTop(),
                i.getSystemWindowInsetRight(), i.getSystemWindowInsetBottom());
            return i;
        });
        setContentView(web);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        web.setWebViewClient(new WebViewClient(){
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r){return true;}
            public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r){
                String url = r.getUrl().toString();
                if(url.startsWith(ORIGIN)) {
                    String path = url.substring(ORIGIN.length());
                    String mime = URLConnection.guessContentTypeFromName(path);
                    if(path.endsWith(".js")) mime="application/javascript";
                    if(path.endsWith(".css")) mime="text/css";
                    try {return new WebResourceResponse(mime == null ? "application/octet-stream" : mime,
                        "UTF-8", getAssets().open(path));} catch(IOException ignored){}
                }
                return new WebResourceResponse("text/plain","UTF-8",null);
            }
        });
        web.addJavascriptInterface(new Bridge(),"Phone");
        web.loadUrl(ORIGIN+"android.html");
    }

    static String read(InputStream input) throws IOException {
        try(BufferedReader reader = new BufferedReader(new InputStreamReader(input,"UTF-8"))){
            StringBuilder result = new StringBuilder();
            String line;
            while((line=reader.readLine())!=null) result.append(line);
            return result.toString();
        }
    }
    void emit(String type,String text){
        runOnUiThread(()->{
            if(!isDestroyed()) web.evaluateJavascript("window.receive("+JSONObject.quote(type)+","+JSONObject.quote(text)+")",null);
        });
    }
    SecretKey key() throws Exception {
        KeyStore ks=KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        if(ks.containsAlias(KEY)) return (SecretKey)ks.getKey(KEY,null);
        KeyGenerator gen=KeyGenerator.getInstance("AES","AndroidKeyStore");
        gen.init(new KeyGenParameterSpec.Builder(KEY,KeyProperties.PURPOSE_ENCRYPT|KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes("GCM").setEncryptionPaddings("NoPadding").build());
        return gen.generateKey();
    }
    String token(String id) throws Exception {
        String[] pair=prefs.getString(id,"").split(":");
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,key(),new GCMParameterSpec(128,Base64.decode(pair[0],0)));
        return new String(cipher.doFinal(Base64.decode(pair[1],0)),"UTF-8");
    }
    JSONObject pendingDraft;
    long expiry;
    void review(String contact,String body){
        try{review(new JSONObject().put("name",contact).put("body",body));}
        catch(JSONException e){emit("error","Review the draft in WhatsApp.");}
    }
    void review(JSONObject draft){
        pendingDraft=draft;
        expiry=SystemClock.elapsedRealtime()+45000;
        if(Controls.service!=null && Ear.active!=null && Ear.active.handsFree){
            emit("reply","Check the draft. Say confirm send or cancel.");
            new Bridge().follow();
        }else emit("reply","Check your draft and tap Send.");
    }
    class Bridge {
        @JavascriptInterface public void offline(boolean wake,String lang){
            runOnUiThread(()->{voice.stop();startEar(wake,lang);});
        }
        @JavascriptInterface public boolean enabled(){return Ear.active!=null&&Ear.active.handsFree;}
        @JavascriptInterface public void disable(){stopService(new Intent(Main.this,Ear.class));}
        @JavascriptInterface public void follow(){
            Ear ear=Ear.active;
            if(ear!=null&&ear.handsFree){
                ear.once=true;
                ear.until=SystemClock.elapsedRealtime()+22000;
            }
        }
        @JavascriptInterface public void permit(String which){
            runOnUiThread(()->{
                try{
                    Uri pkg=Uri.parse("package:"+getPackageName());
                    switch(which){
                        case "overlay":startActivity(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,pkg));break;
                        case "brightness":startActivity(new Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS,pkg));break;
                        case "controls":startActivity(new Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS));break;
                        case "camera":requestPermissions(new String[]{"android.permission.CAMERA"},52);break;
                        case "notifications":if(Build.VERSION.SDK_INT>=33)requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"},53);break;
                    }
                }catch(Exception e){emit("error","Open Android settings for this permission.");}
            });
        }
        @JavascriptInterface public void progress(String text){
            Ear ear=Ear.active;
            if(ear!=null)ear.caption(text);
        }
        @JavascriptInterface public void clearDraft(){runOnUiThread(()->pendingDraft=null);}
        @JavascriptInterface public void minimize(){runOnUiThread(()->moveTaskToBack(true));}
        @JavascriptInterface public boolean has(String id){return prefs.contains(id);}
        @JavascriptInterface public boolean save(String id,String value){
            try {
                if(!providers.has(id)) return false;
                if(value.isEmpty()) return prefs.edit().remove(id).commit();
                Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
                cipher.init(Cipher.ENCRYPT_MODE,key());
                String sealed=Base64.encodeToString(cipher.getIV(),2)+":"+Base64.encodeToString(cipher.doFinal(value.getBytes("UTF-8")),2);
                return prefs.edit().putString(id,sealed).commit();
            } catch(Exception e){return false;}
        }
        @JavascriptInterface public void ask(String id,String model,String messages){
            new Thread(()->{
                HttpURLConnection c=null;
                try {
                    String base=providers.getJSONObject(id).getString("base");
                    c=(HttpURLConnection)new URL(base+"/chat/completions").openConnection();
                    c.setInstanceFollowRedirects(false);
                    c.setConnectTimeout(10000);
                    c.setReadTimeout(40000);
                    c.setDoOutput(true);
                    c.setRequestProperty("Authorization","Bearer "+token(id));
                    c.setRequestProperty("Content-Type","application/json");
                    JSONObject body=new JSONObject().put("model",model).put("messages",new JSONArray(messages));
                    try(OutputStream out=c.getOutputStream()){out.write(body.toString().getBytes("UTF-8"));}
                    int code=c.getResponseCode();
                    if(code!=200){emit("error","Provider returned "+code+". Check your key, model and quota.");return;}
                    String answer=new JSONObject(read(c.getInputStream())).getJSONArray("choices")
                        .getJSONObject(0).getJSONObject("message").getString("content");
                    emit("reply",answer);
                }catch(Exception e){emit("error","Connection failed. Check your internet and provider settings.");}
                finally{if(c!=null)c.disconnect();}
            }).start();
        }
        @JavascriptInterface public void speak(String text,String lang){
            runOnUiThread(()->{
                voice.stop();
                if(ready && !text.isEmpty()){
                    voice.setLanguage(Locale.forLanguageTag(lang));
                    Ear ear=Ear.active;
                    if(ear!=null)ear.muted=SystemClock.elapsedRealtime()+800;
                    voice.speak(text,TextToSpeech.QUEUE_FLUSH,null,"reply");
                }
            });
        }
        @JavascriptInterface public void listen(String lang){
            runOnUiThread(()->{
                voice.stop();
                Intent i=new Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                    .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                    .putExtra(RecognizerIntent.EXTRA_LANGUAGE,lang);
                try {startActivityForResult(i,1);}
                catch(Exception e){emit("error","Enable a speech recognition service on this phone.");}
            });
        }
        @JavascriptInterface public void action(String name,String arg){
            runOnUiThread(()->{
                try {
                    Intent i;
                    String q=Uri.encode(arg);
                    switch(name){
                        case "sendDraft":
                            JSONObject pending=pendingDraft;
                            pendingDraft=null;
                            if(pending!=null && SystemClock.elapsedRealtime()<expiry
                                && Controls.service!=null && Controls.service.send(pending))
                                emit("reply","Tapped Send.");
                            else emit("error","Could not verify the draft. Check the recipient and tap Send yourself.");
                            return;
                        case "mail":
                            JSONObject email=new JSONObject(arg);
                            i=new Intent(Intent.ACTION_SENDTO,Uri.parse("mailto:"+Uri.encode(email.getString("to"))+
                                "?subject="+Uri.encode(email.getString("subject"))+"&body="+Uri.encode(email.getString("body"))));
                            i.setPackage("com.google.android.gm");
                            startActivity(i);
                            review(email);
                            return;
                        case "whatsapp":
                            JSONObject msg=new JSONObject(arg);
                            i=getPackageManager().getLaunchIntentForPackage("com.whatsapp");
                            if(i==null)throw new ActivityNotFoundException();
                            startActivity(i);
                            if(Controls.service==null){emit("error","Enable ARES voice controls to search chats.");return;}
                            Controls.service.whatsapp(msg.getString("name"),msg.optString("body"),0,14);
                            return;
                        case "control":
                            if(Controls.service!=null&&Controls.service.execute(arg))emit("reply","Done.");
                            else emit("error","Check ARES voice controls and the current screen.");
                            return;
                        case "data":
                            i=new Intent(Build.VERSION.SDK_INT>=29?Settings.Panel.ACTION_INTERNET_CONNECTIVITY:Settings.ACTION_WIRELESS_SETTINGS);
                            break;
                        case "torch":
                            android.hardware.camera2.CameraManager cameras=getSystemService(android.hardware.camera2.CameraManager.class);
                            for(String camera:cameras.getCameraIdList()){
                                if(Boolean.TRUE.equals(cameras.getCameraCharacteristics(camera).get(android.hardware.camera2.CameraCharacteristics.FLASH_INFO_AVAILABLE))){
                                    cameras.setTorchMode(camera,arg.equals("on"));
                                    emit("reply","Flashlight "+arg);return;
                                }
                            }
                            throw new IllegalStateException();
                        case "adjust":
                            getSystemService(AudioManager.class).adjustStreamVolume(3,Integer.parseInt(arg),AudioManager.FLAG_SHOW_UI);
                            emit("reply","Volume adjusted.");return;
                        case "brightness":
                            if(!Settings.System.canWrite(Main.this)){emit("error","Allow brightness changes in Settings.");return;}
                            int old=Settings.System.getInt(getContentResolver(),Settings.System.SCREEN_BRIGHTNESS);
                            boolean changed=Settings.System.putInt(getContentResolver(),Settings.System.SCREEN_BRIGHTNESS,
                                Math.max(10,Math.min(255,old+Integer.parseInt(arg)*35)));
                            emit(changed?"reply":"error",changed?"Brightness adjusted.":"Brightness unavailable.");return;
                        case "search": i=new Intent(Intent.ACTION_VIEW,Uri.parse("https://www.google.com/search?q="+q));break;
                        case "youtube": i=new Intent(Intent.ACTION_VIEW,Uri.parse("https://www.youtube.com/results?search_query="+q));break;
                        case "map": i=new Intent(Intent.ACTION_VIEW,Uri.parse("geo:0,0?q="+q));break;
                        case "call": i=new Intent(Intent.ACTION_DIAL,Uri.parse("tel:"+q));break;
                        case "message": i=new Intent(Intent.ACTION_SENDTO,Uri.parse("smsto:")).putExtra("sms_body",arg);break;
                        case "calendar": i=new Intent(Intent.ACTION_INSERT,CalendarContract.Events.CONTENT_URI).putExtra(CalendarContract.Events.TITLE,arg);break;
                        case "timer": i=new Intent(AlarmClock.ACTION_SET_TIMER).putExtra(AlarmClock.EXTRA_LENGTH,Integer.parseInt(arg));break;
                        case "settings": i=new Intent(Settings.ACTION_SETTINGS);break;
                        case "camera": i=new Intent(MediaStore.INTENT_ACTION_STILL_IMAGE_CAMERA);break;
                        case "volume":
                            AudioManager audio=getSystemService(AudioManager.class);
                            int level=Math.round(audio.getStreamMaxVolume(3)*Integer.parseInt(arg)/100f);
                            audio.setStreamVolume(3,level,AudioManager.FLAG_SHOW_UI);
                            emit("reply","Media volume adjusted.");return;
                        case "app":
                            PackageManager pm=getPackageManager();
                            i=null;
                            for(ResolveInfo app:pm.queryIntentActivities(new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER),0)){
                                if(app.loadLabel(pm).toString().equalsIgnoreCase(arg)){
                                    i=pm.getLaunchIntentForPackage(app.activityInfo.packageName);break;
                                }
                            }
                            if(i==null){emit("error","I couldn't find "+arg+". Try its exact app name.");return;}
                            break;
                        default:return;
                    }
                    startActivity(i);
                    if(name.equals("youtube"))new Bridge().follow();
                    emit("reply","Opened on your phone.");
                }catch(Exception e){emit("error","This action is unavailable on this device.");}
            });
        }
    }
    protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==1){
            ArrayList<String> words=data==null?null:data.getStringArrayListExtra(RecognizerIntent.EXTRA_RESULTS);
            if(result==RESULT_OK && words!=null && !words.isEmpty()) emit("heard",words.get(0));
            else emit("cancel","");
        }
    }
    public void onBackPressed(){web.evaluateJavascript("window.goBack()",null);}
    protected void onDestroy(){
        if(host==this){host=null;stopService(new Intent(this,Ear.class));}
        voice.shutdown();
        web.destroy();
        super.onDestroy();
    }
}
