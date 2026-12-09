package com.exampleuser.localbrain;

import android.app.Notification;
import android.content.SharedPreferences;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import org.json.JSONArray;
import org.json.JSONObject;

/* 2.7.17: the status panel's mail tile. Only in the kiosk build's manifest, and only after someone turns on
   "Notification access" for Local-Brain on the board. Keeps sender + subject of the last few Gmail notifications
   on the board itself (never sent to the hub). */
public class MailListener extends NotificationListenerService {
    @Override
    public void onListenerConnected() {
        try { for (StatusBarNotification n : getActiveNotifications()) take(n); } catch (Exception e) { }
    }

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) { take(sbn); }

    private void take(StatusBarNotification sbn) {
        try {
            if (sbn == null || !"com.google.android.gm".equals(sbn.getPackageName())) return;
            Notification n = sbn.getNotification();
            if ((n.flags & Notification.FLAG_GROUP_SUMMARY) != 0) return;
            Bundle x = n.extras;
            CharSequence t = x.getCharSequence(Notification.EXTRA_TITLE), s = x.getCharSequence(Notification.EXTRA_TEXT);
            if (t == null) return;
            String key = sbn.getKey();
            SharedPreferences p = getSharedPreferences("mail", MODE_PRIVATE);
            JSONArray old = new JSONArray(p.getString("list", "[]")), out = new JSONArray();
            JSONObject o = new JSONObject();
            o.put("from", cut(t.toString(), 60)); o.put("subject", cut(s == null ? "" : s.toString(), 140)); o.put("t", sbn.getPostTime()); o.put("k", key);
            out.put(o);
            for (int i = 0; i < old.length() && out.length() < 10; i++) {
                JSONObject y = old.getJSONObject(i);
                if (!key.equals(y.optString("k"))) out.put(y);
            }
            p.edit().putString("list", out.toString()).apply();
        } catch (Exception e) { }
    }

    static String cut(String s, int n) { return s.length() > n ? s.substring(0, n) : s; }
}
