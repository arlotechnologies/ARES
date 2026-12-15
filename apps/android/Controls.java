package com.arlotechnologies.ares;
import android.accessibilityservice.AccessibilityService;
import android.view.accessibility.*;
import android.os.*;
import java.util.*;

public class Controls extends AccessibilityService {
    static Controls service;
    public void onServiceConnected(){service=this;}
    public void onAccessibilityEvent(AccessibilityEvent e){}
    public void onInterrupt(){}
    public void onDestroy(){if(service==this)service=null;super.onDestroy();}
    static boolean click(AccessibilityNodeInfo n){
        while(n!=null){
            if(n.isClickable() && n.isEnabled())return n.performAction(AccessibilityNodeInfo.ACTION_CLICK);
            n=n.getParent();
        }
        return false;
    }
    static AccessibilityNodeInfo find(AccessibilityNodeInfo node,String wanted){
        if(node==null)return null;
        String id=String.valueOf(node.getViewIdResourceName());
        String label=String.valueOf(node.getContentDescription());
        if(node.isVisibleToUser() && !node.isPassword()){
            if(wanted.equals("@edit") && node.isEditable())return node;
            if(wanted.equals("@video") && node.isClickable() && label.matches("(?is).*(minutes?|seconds?|views).*")
                && !label.matches("(?is).*(sponsored|advertisement|shorts).*"))return node;
            if(wanted.equals("@close") && (id.endsWith("/close_tab_button")||label.equalsIgnoreCase("Close tab")))return node;
            if(wanted.equals("@search") && (id.endsWith("/menuitem_search")||label.equalsIgnoreCase("Search")))return node;
            if(!wanted.startsWith("@") && wanted.equalsIgnoreCase(String.valueOf(node.getText())))return node;
        }
        for(int j=0;j<node.getChildCount();j++){
            AccessibilityNodeInfo found=find(node.getChild(j),wanted);
            if(found!=null)return found;
        }
        return null;
    }
    static boolean write(AccessibilityNodeInfo field,String text){
        if(field==null)return false;
        Bundle b=new Bundle();
        b.putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,text);
        return field.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,b);
    }
    AccessibilityNodeInfo root(String pkg){
        AccessibilityNodeInfo n=getRootInActiveWindow();
        return n!=null && pkg.contentEquals(n.getPackageName())?n:null;
    }
    static boolean named(AccessibilityNodeInfo n,String id,String value){
        List<AccessibilityNodeInfo> fields=n.findAccessibilityNodeInfosByViewId(id);
        return fields.size()==1 && fields.get(0).isVisibleToUser()
            && value.equalsIgnoreCase(String.valueOf(fields.get(0).getText()));
    }
    boolean send(org.json.JSONObject draft){
        boolean mail=draft.has("to");
        String pkg=mail?"com.google.android.gm":"com.whatsapp";
        AccessibilityNodeInfo n=root(pkg);
        if(n==null)return false;
        if(mail){
            if(!named(n,pkg+":id/to",draft.optString("to"))
                || !named(n,pkg+":id/subject",draft.optString("subject"))
                || !named(n,pkg+":id/body",draft.optString("body")))return false;
        }else if(!named(n,pkg+":id/conversation_contact_name",draft.optString("name"))
            || !named(n,pkg+":id/entry",draft.optString("body")))return false;
        List<AccessibilityNodeInfo> buttons=n.findAccessibilityNodeInfosByViewId(pkg+":id/send");
        return buttons.size()==1 && buttons.get(0).isVisibleToUser() && click(buttons.get(0));
    }
    boolean execute(String command){
        switch(command){
            case "notifications":return performGlobalAction(GLOBAL_ACTION_NOTIFICATIONS);
            case "back":return performGlobalAction(GLOBAL_ACTION_BACK);
            case "home":return performGlobalAction(GLOBAL_ACTION_HOME);
            case "recents":return performGlobalAction(GLOBAL_ACTION_RECENTS);
            case "close":return click(find(root("com.android.chrome"),"@close"));
            case "play":return click(find(root("com.google.android.youtube"),"@video"));
            default:return false;
        }
    }
    void whatsapp(String contact,String draft,int step,int tries){
        Main app=Main.host;
        if(app==null)return;
        AccessibilityNodeInfo n=root("com.whatsapp");
        boolean ok=false;
        if(n!=null){
            if(step==0 && named(n,"com.whatsapp:id/conversation_contact_name",contact)) {whatsapp(contact,draft,3,tries);return;}
            if(step==0)ok=click(find(n,"@search"));
            if(step==1)ok=write(find(n,"@edit"),contact);
            if(step==2)ok=click(find(n,contact));
            if(step==3 && named(n,"com.whatsapp:id/conversation_contact_name",contact)){
                if(draft.isEmpty()){app.emit("reply","Chat opened.");return;}
                for(AccessibilityNodeInfo entry:n.findAccessibilityNodeInfosByViewId("com.whatsapp:id/entry")){
                    if(entry.isEditable() && (entry.getText()==null||entry.getText().length()==0||entry.isShowingHintText()) && write(entry,draft)){
                        app.review(contact,draft);return;
                    }
                }
            }
        }
        if(tries<=0){app.emit("error","Please finish in WhatsApp. Check the contact and draft.");return;}
        int next=ok?step+1:step;
        new Handler(getMainLooper()).postDelayed(()->whatsapp(contact,draft,next,tries-1),550);
    }
}
