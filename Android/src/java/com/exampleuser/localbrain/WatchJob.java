package com.exampleuser.localbrain;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.os.BatteryManager;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import org.json.JSONArray;
import org.json.JSONObject;

/**
 * 2.7.5 (Nov 30): "Watch the hub" - the house runner on the phone (hub: parts\89zzzzzzz_house.py).
 * Android runs this every 15 minutes, only while the phone charges and has a network (JobScheduler; survives a reboot).
 * It only tests whether the hub's phone door answers (a TCP connect: no key, no fingerprint, nothing sent). Hub down = two
 * checks in a row with no answer while the phone's own network works. One notice per outage, one when it is back; in quiet
 * hours (from the hub, default 23:00-07:00) they wait and one notice goes out at the first check after. The outages are kept
 * here and the app sends them to the hub (op "house") the next time it is open; the hub's ack drops them.
 */
public class WatchJob extends JobService {
    static final int JOB_ID = 4711;
    static final String CH = "lb_down";
    static final String P = "watch";
    static final int CONNECT_MS = 4000;

    @Override
    public boolean onStartJob(final JobParameters params) {
        new Thread(new Runnable() {
            @Override
            public void run() {
                try { check(WatchJob.this); } catch (Throwable t) { }
                jobFinished(params, false);
            }
        }).start();
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) { return false; }

    // ------------------------------------------------------------------ switch
    static SharedPreferences sp(Context c) { return c.getSharedPreferences(P, 0); }
    static boolean on(Context c) { return sp(c).getBoolean("on", false); }

    static void set(Context c, boolean on) {
        sp(c).edit().putBoolean("on", on).putInt("misses", 0).apply();
        JobScheduler js = (JobScheduler) c.getSystemService(Context.JOB_SCHEDULER_SERVICE);
        if (js == null) return;
        if (!on) { js.cancel(JOB_ID); return; }
        JobInfo ji = new JobInfo.Builder(JOB_ID, new ComponentName(c, WatchJob.class))
                .setPeriodic(15 * 60 * 1000L)
                .setRequiresCharging(true)
                .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPersisted(true)
                .build();
        js.schedule(ji);
    }

    // ------------------------------------------------------------------ the check
    static String stamp(long t) { return new SimpleDateFormat("yyyy-MM-dd HH:mm", Locale.US).format(new Date(t)); }

    static boolean ownNetworkOk(Context c) {
        try {
            ConnectivityManager cm = (ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE);
            Network n = cm.getActiveNetwork(); if (n == null) return false;
            NetworkCapabilities nc = cm.getNetworkCapabilities(n);
            return nc != null && nc.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED);
        } catch (Exception e) { return false; }
    }

    static boolean onWifi(Context c) {
        try {
            ConnectivityManager cm = (ConnectivityManager) c.getSystemService(Context.CONNECTIVITY_SERVICE);
            NetworkCapabilities nc = cm.getNetworkCapabilities(cm.getActiveNetwork());
            return nc != null && nc.hasTransport(NetworkCapabilities.TRANSPORT_WIFI);
        } catch (Exception e) { return false; }
    }

    static boolean charging(Context c) {
        try {
            BatteryManager bm = (BatteryManager) c.getSystemService(Context.BATTERY_SERVICE);
            return bm != null && bm.isCharging();
        } catch (Exception e) { return false; }
    }

    /** the same addresses the app uses: home ones on Wi-Fi first, then the away (Tailscale) one */
    static List<String[]> hosts(Context c) {
        SharedPreferences h = c.getSharedPreferences("hub2", 0);
        int port = h.getInt("port", 8193);
        List<String[]> out = new ArrayList<String[]>();
        String away = h.getString("away", "");
        if (onWifi(c)) {
            try {
                JSONArray a = new JSONArray(h.getString("home", "[]"));
                for (int i = 0; i < a.length(); i++) if (!a.optString(i).isEmpty()) out.add(new String[]{a.optString(i), "home"});
            } catch (Exception e) { }
        }
        if (!away.isEmpty()) out.add(new String[]{away, "away"});
        for (String[] x : out) if (!x[0].contains(":")) x[0] = x[0] + ":" + port;
        return out;
    }

    static boolean answers(String hostPort) {
        int i = hostPort.lastIndexOf(':');
        Socket s = new Socket();
        try {
            s.connect(new InetSocketAddress(hostPort.substring(0, i), Integer.parseInt(hostPort.substring(i + 1))), CONNECT_MS);
            return true;
        } catch (Exception e) { return false; }
        finally { try { s.close(); } catch (Exception e) { } }
    }

    static boolean quietNow(Context c) {
        String q = sp(c).getString("quiet", "23:00-07:00");
        try {
            String[] p = q.split("-");
            int a = Integer.parseInt(p[0].substring(0, 2)) * 60 + Integer.parseInt(p[0].substring(3, 5));
            int b = Integer.parseInt(p[1].substring(0, 2)) * 60 + Integer.parseInt(p[1].substring(3, 5));
            Calendar k = Calendar.getInstance(); int n = k.get(Calendar.HOUR_OF_DAY) * 60 + k.get(Calendar.MINUTE);
            if (a == b) return false;
            return a < b ? (n >= a && n < b) : (n >= a || n < b);
        } catch (Exception e) { return false; }
    }

    static synchronized void check(Context c) throws Exception {
        if (!on(c)) return;
        SharedPreferences s = sp(c);
        long now = System.currentTimeMillis();
        SharedPreferences.Editor e = s.edit().putLong("last_check", now);
        if (!ownNetworkOk(c)) { e.putString("note", "no working network on the phone: not counted").apply(); releaseHeld(c); return; }
        boolean up = false; String via = "";
        for (String[] h : hosts(c)) { if (answers(h[0])) { up = true; via = h[1]; break; } }
        e.putString("note", "").putBoolean("away", !"home".equals(via) && !onWifi(c));
        long downSince = s.getLong("down_since", 0);
        if (up) {
            e.putInt("misses", 0).putLong("last_ok", now);
            if (downSince > 0) {
                JSONArray outs = new JSONArray(s.getString("outages", "[]"));
                JSONObject o = new JSONObject(); o.put("from", stamp(downSince)); o.put("to", stamp(now)); o.put("what", "panel");
                outs.put(o);
                while (outs.length() > 20) outs.remove(0);
                e.putString("outages", outs.toString()).putLong("down_since", 0);
                e.apply();
                notice(c, "Local-Brain is back", "Local-Brain answers again (down from " + stamp(downSince).substring(11) + " to " + stamp(now).substring(11) + ").");
            } else e.apply();
        } else {
            int m = s.getInt("misses", 0) + 1;
            e.putInt("misses", m);
            if (m >= 2 && downSince == 0) {
                long since = s.getLong("last_ok", 0); if (since == 0) since = now;
                e.putLong("down_since", since).apply();
                notice(c, "Local-Brain is down", "Your hub has not answered since " + stamp(since).substring(11) + ".");
            } else e.apply();
        }
        releaseHeld(c);
    }

    // ------------------------------------------------------------------ notices
    static void notice(Context c, String title, String text) {
        SharedPreferences s = sp(c);
        s.edit().putString("alarm", text).putString("alarm_at", stamp(System.currentTimeMillis())).apply();
        if (quietNow(c)) {
            try {
                JSONArray h = new JSONArray(s.getString("held", "[]")); h.put(text);
                while (h.length() > 10) h.remove(0);
                s.edit().putString("held", h.toString()).apply();
            } catch (Exception x) { }
            return;
        }
        show(c, title, text);
    }

    static void releaseHeld(Context c) {
        if (quietNow(c)) return;
        SharedPreferences s = sp(c);
        try {
            JSONArray h = new JSONArray(s.getString("held", "[]"));
            if (h.length() == 0) return;
            s.edit().putString("held", "[]").apply();
            long down = s.getLong("down_since", 0);
            if (down > 0) show(c, "Local-Brain is still down", "Your hub has been down since " + stamp(down) + ".");
            else show(c, "Local-Brain overnight", "While you slept: " + h.optString(h.length() - 1) + (h.length() > 1 ? " (" + h.length() + " notices)" : ""));
        } catch (Exception x) { }
    }

    static void show(Context c, String title, String text) {
        try {
            NotificationManager nm = (NotificationManager) c.getSystemService(Context.NOTIFICATION_SERVICE);
            nm.createNotificationChannel(new NotificationChannel(CH, "Local-Brain down", NotificationManager.IMPORTANCE_HIGH));
            Intent open = new Intent(c, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            PendingIntent pi = PendingIntent.getActivity(c, 2, open, PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_UPDATE_CURRENT);
            Notification n = new Notification.Builder(c, CH).setSmallIcon(R.mipmap.ic_launcher).setContentTitle(title).setContentText(text)
                    .setStyle(new Notification.BigTextStyle().bigText(text)).setContentIntent(pi).setAutoCancel(true).build();
            nm.notify(JOB_ID, n);
        } catch (Exception x) { }
    }

    // ------------------------------------------------------------------ for the app screen and the report to the hub
    static String state(Context c) {
        SharedPreferences s = sp(c);
        JSONObject o = new JSONObject();
        try {
            o.put("on", s.getBoolean("on", false));
            o.put("last_check", s.getLong("last_check", 0) > 0 ? stamp(s.getLong("last_check", 0)) : "");
            o.put("last_ok", s.getLong("last_ok", 0) > 0 ? stamp(s.getLong("last_ok", 0)) : "");
            o.put("down_since", s.getLong("down_since", 0) > 0 ? stamp(s.getLong("down_since", 0)) : "");
            o.put("outages", new JSONArray(s.getString("outages", "[]")));
            o.put("held", new JSONArray(s.getString("held", "[]")).length());
            o.put("quiet", s.getString("quiet", "23:00-07:00"));
            o.put("alarm", s.getString("alarm", ""));
            o.put("alarm_at", s.getString("alarm_at", ""));
            o.put("note", s.getString("note", ""));
            o.put("away", s.getBoolean("away", false));
            o.put("charging", charging(c));
        } catch (Exception e) { }
        return o.toString();
    }

    /** the hub's answer to op "house": drop the outages it acked, keep its quiet hours */
    static void ack(Context c, String json) {
        try {
            JSONObject r = new JSONObject(json);
            SharedPreferences s = sp(c);
            JSONArray a = r.optJSONArray("ack");
            if (a != null && a.length() > 0) {
                JSONArray outs = new JSONArray(s.getString("outages", "[]")), keep = new JSONArray();
                for (int i = 0; i < outs.length(); i++) {
                    JSONObject o = outs.getJSONObject(i); boolean gone = false;
                    for (int k = 0; k < a.length(); k++) if (o.optString("from").equals(a.optString(k))) gone = true;
                    if (!gone) keep.put(o);
                }
                s.edit().putString("outages", keep.toString()).apply();
            }
            JSONObject h = r.optJSONObject("health");
            String q = h == null ? "" : h.optString("quiet", "");
            if (q.matches("^([01]\\d|2[0-3]):[0-5]\\d-([01]\\d|2[0-3]):[0-5]\\d$")) s.edit().putString("quiet", q).apply();
        } catch (Exception e) { }
    }
}
