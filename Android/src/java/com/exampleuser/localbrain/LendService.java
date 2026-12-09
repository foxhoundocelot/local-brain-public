package com.exampleuser.localbrain;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.net.ConnectivityManager;
import android.net.NetworkCapabilities;
import android.os.Build;
import android.os.IBinder;
import android.provider.Settings;
import com.exampleuser.localbrain.PhoneModel;
import java.io.File;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import org.json.JSONArray;
import org.json.JSONObject;

/* loaded from: classes.dex */
public class LendService extends Service {
    static final String CH = "lend";
    static final double MAX_TEMP_C = 42.0d;
    private Thread loop;
    private PhoneModel pm;
    private volatile boolean run = false;
    static volatile boolean active = false;
    static volatile String status = "off";
    static volatile String model = "";
    static volatile boolean accepted = false;
    // Nov 24 (2.7.3): a model the hub sends (beat reply get_model) - download state, reported back in each beat
    static volatile String dlFile = "", dlState = "", dlErr = "";
    static volatile long dlDone = 0, dlTotal = 0, dlAt = 0;
    private long[] cpuPrev = null;     // {cpu ticks of this app's processes, ms}
    private long[] netPrev = null;     // {bytes down, bytes up, ms}

    // Nov 23 (2.7.2): numbers for the hub's Cluster graphs, in the same units as a Neuron PC (cpu %, memory GB, network bytes/s, uptime h).
    // Android 8+ hides the whole phone's CPU use, so cpu is this app's own processes (the app + its model server) over all cores - which is
    // what the cluster puts on the phone anyway.
    private Double cpuPct() {
        try {
            int uid = android.os.Process.myUid(); long ticks = 0;
            File[] ps = new File("/proc").listFiles();
            if (ps == null) return null;
            for (File p : ps) {
                String n = p.getName();
                if (n.isEmpty() || !Character.isDigit(n.charAt(0))) continue;
                try {
                    if (android.system.Os.stat(p.getPath()).st_uid != uid) continue;
                    String st = PhoneModel.read(new java.io.FileInputStream(new File(p, "stat")));
                    String[] f = st.substring(st.lastIndexOf(')') + 2).trim().split(" ");
                    ticks += Long.parseLong(f[11]) + Long.parseLong(f[12]);
                } catch (Exception e) { }
            }
            long now = android.os.SystemClock.elapsedRealtime();
            long[] prev = cpuPrev; cpuPrev = new long[]{ticks, now};
            if (prev == null || now <= prev[1] || ticks < prev[0]) return null;
            double pct = (ticks - prev[0]) / 100.0d / ((now - prev[1]) / 1000.0d) / Runtime.getRuntime().availableProcessors() * 100.0d;
            return Math.round(Math.min(100.0d, pct) * 10.0d) / 10.0d;
        } catch (Exception e) { return null; }
    }

    private void addHw(JSONObject hw) throws Exception {
        android.app.ActivityManager.MemoryInfo mi = new android.app.ActivityManager.MemoryInfo();
        ((android.app.ActivityManager) getSystemService("activity")).getMemoryInfo(mi);
        double g = 1024.0d * 1024.0d * 1024.0d;
        hw.put("ram_used", Math.round((mi.totalMem - mi.availMem) / g * 10.0d) / 10.0d);
        hw.put("ram_total", Math.round(mi.totalMem / g * 10.0d) / 10.0d);
        Double cpu = cpuPct();
        if (cpu != null) hw.put("cpu", cpu);
        long rx = android.net.TrafficStats.getTotalRxBytes(), tx = android.net.TrafficStats.getTotalTxBytes(), now = android.os.SystemClock.elapsedRealtime();
        if (rx >= 0 && tx >= 0) {
            long[] prev = netPrev; netPrev = new long[]{rx, tx, now};
            if (prev != null && now > prev[2] && rx >= prev[0] && tx >= prev[1]) {
                double dt = (now - prev[2]) / 1000.0d;
                hw.put("net_down", Math.round((rx - prev[0]) / dt)); hw.put("net_up", Math.round((tx - prev[1]) / dt));
            }
        }
        hw.put("uptime_h", Math.round(now / 3.6e6d * 10.0d) / 10.0d);
    }

    static void start(Context context) {
        context.startForegroundService(new Intent(context, (Class<?>) LendService.class));
    }

    static void stop(Context context) {
        context.stopService(new Intent(context, (Class<?>) LendService.class));
    }

    @Override // android.app.Service
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override // android.app.Service
    public void onCreate() {
        super.onCreate();
        this.pm = new PhoneModel(this, new PhoneModel.Say() { // from class: com.exampleuser.localbrain.LendService$$ExternalSyntheticLambda0
            @Override // com.exampleuser.localbrain.PhoneModel.Say
            public final void say(String str, JSONObject jSONObject) {
                LendService.lambda$onCreate$0(str, jSONObject);
            }
        });
        ((NotificationManager) getSystemService("notification")).createNotificationChannel(new NotificationChannel(CH, "Lending to the cluster", 2));
        Notification note = note("Lending this phone to Local-Brain (only while charging on home Wi-Fi)");
        if (Build.VERSION.SDK_INT < 34) {
            startForeground(1, note);
        } else {
            startForeground(1, note, 1073741824);
        }
    }

    static /* synthetic */ void lambda$onCreate$0(String str, JSONObject j) {
        if ("download".equals(str)) { dlFile = j.optString("file", dlFile); dlDone = j.optLong("done", 0); dlTotal = j.optLong("total", 0); dlState = "downloading"; }
        else if ("downloaded".equals(str)) { dlState = "done"; dlDone = dlTotal; }
        else if ("download_error".equals(str)) { dlState = "error"; dlErr = j.optString("error", ""); }
    }

    // the hub asked for a model: download it (Hugging Face only, like the app's own Download), then lend that one
    private void handlePush(JSONObject gm, SharedPreferences sp) {
        String url = gm.optString("url", "");
        if (!url.startsWith("https://huggingface.co/") || !url.toLowerCase().endsWith(".gguf")) return;
        String file = url.substring(url.lastIndexOf('/') + 1);
        if (file.isEmpty() || file.contains("..") || file.contains("\\")) return;
        if (new File(new File(getFilesDir(), "models"), file).isFile()) {
            if (gm.optBoolean("use", true) && !file.equals(sp.getString("lend_model", ""))) {
                sp.edit().putString("lend_model", file).apply();
                say("Switching to " + file.replace(".gguf", "") + " (sent by the hub)");
            }
            return;
        }
        if ("downloading".equals(dlState)) return;
        if ("error".equals(dlState) && file.equals(dlFile) && System.currentTimeMillis() - dlAt < 600000L) return;     // a failed try: wait 10 min
        dlFile = file; dlState = "downloading"; dlDone = 0; dlTotal = 0; dlErr = ""; dlAt = System.currentTimeMillis();
        say("Downloading " + file.replace(".gguf", "") + " (sent by the hub)");
        this.pm.download(url, true);
    }

    private Notification note(String str) {
        return new Notification.Builder(this, CH).setContentTitle("Local-Brain").setContentText(str).setSmallIcon(android.R.drawable.stat_sys_upload).setOngoing(true).setContentIntent(PendingIntent.getActivity(this, 0, new Intent(this, (Class<?>) MainActivity.class), 67108864)).build();
    }

    @Override // android.app.Service
    public int onStartCommand(Intent intent, int i, int i2) {
        if (this.loop == null || !this.loop.isAlive()) {
            this.run = true;
            active = true;
            this.loop = new Thread(new Runnable() { // from class: com.exampleuser.localbrain.LendService$$ExternalSyntheticLambda1
                @Override // java.lang.Runnable
                public final void run() {
                    LendService.this.work();
                }
            }, CH);
            this.loop.start();
        }
        return 1;
    }

    @Override // android.app.Service
    public void onDestroy() {
        this.run = false;
        active = false;
        status = "off";
        accepted = false;
        if (this.loop != null) {
            this.loop.interrupt();
        }
        quit();
        super.onDestroy();
    }

    private void quit() {
        PhoneModel.lan = false;
        if (PhoneModel.onLan()) {
            PhoneModel.stop();
        }
    }

    private void say(String str) {
        if (str.equals(status)) {
            return;
        }
        status = str;
        try {
            ((NotificationManager) getSystemService("notification")).notify(1, note(str));
        } catch (Exception e) {
        }
    }

    /* JADX INFO: Access modifiers changed from: private */
    public void work() {
        String str;
        SharedPreferences sharedPreferences = getSharedPreferences("hub2", 0);
        int fails = 0;
        while (this.run) {
            try {
                try {
                    Intent registerReceiver = registerReceiver(null, new IntentFilter("android.intent.action.BATTERY_CHANGED"));
                    boolean z = (registerReceiver == null || registerReceiver.getIntExtra("plugged", 0) == 0) ? false : true;
                    double intExtra = registerReceiver == null ? 0.0d : registerReceiver.getIntExtra("temperature", 0) / 10.0d;
                    int intExtra2 = registerReceiver != null ? (registerReceiver.getIntExtra("level", -1) * 100) / Math.max(1, registerReceiver.getIntExtra("scale", 100)) : -1;
                    String pickModel = pickModel(sharedPreferences);
                    if (!z) {
                        str = "Paused: not charging";
                    } else if (intExtra > MAX_TEMP_C) {
                        str = String.format("Paused: battery %.0f C (over %.0f C)", Double.valueOf(intExtra), Double.valueOf(MAX_TEMP_C));
                    } else if (onWifi()) {
                        str = pickModel.isEmpty() ? "Paused: no Phone AI model on this phone yet" : "";
                    } else {
                        str = "Paused: not on Wi-Fi";
                    }
                    if (!str.isEmpty()) {
                        quit();
                        say(str);
                        sleep(10000L);
                    } else {
                        String homeHub = homeHub(sharedPreferences);
                        if (homeHub.isEmpty()) {
                            quit();
                            say("Paused: pair with the hub first");
                            sleep(15000L);
                        } else if (fails >= 3) {
                            // audit A54 (Nov 23): the hub stopped answering - back off (5, 10, 20, 40, then 60 min) and do NOT load the
                            // model again until a heartbeat gets through (it used to reload 1-2.5 GB every few seconds, all night,
                            // on whatever Wi-Fi the phone was on)
                            long waitMin = Math.min(60L, 5L << Math.min(4, fails - 3));
                            say("Paused: the hub does not answer - next try in " + waitMin + " min");
                            sleep(waitMin * 60000L);
                            try {
                                beat(homeHub, sharedPreferences.getInt("port", 8193) - 2, pickModel, intExtra, intExtra2);
                                fails = 0;
                            } catch (InterruptedException ie) {
                                throw ie;
                            } catch (Exception e) {
                                fails++;
                            }
                        } else {
                            PhoneModel.lan = true;
                            if (!PhoneModel.alive() || !PhoneModel.onLan() || !pickModel.equals(PhoneModel.running())) {
                                if (PhoneModel.busy() > 0 && PhoneModel.alive()) {
                                    // audit A61 (Nov 26): the phone's own chat is answering - don't swap the model under it
                                    say("Waiting: the phone's own chat is answering");
                                    sleep(5000L);
                                    continue;
                                }
                                say("Starting the phone model for the cluster");
                                this.pm.start(pickModel, true);
                            }
                            model = pickModel;
                            try {
                                JSONObject ans = beat(homeHub, sharedPreferences.getInt("port", 8193) - 2, pickModel, intExtra, intExtra2);
                                accepted = ans.optBoolean("accepted", false);
                                JSONObject gm = ans.optJSONObject("get_model");
                                if (accepted && gm != null) handlePush(gm, sharedPreferences);
                                say(accepted ? "Lent to the cluster: " + pickModel.replace(".gguf", "") : "Waiting: accept this phone on the hub's Neurons page");
                                fails = 0;
                                sleep(Math.max(3, ans.optInt("beat_s", 5)) * 1000L);
                            } catch (InterruptedException ie) {
                                throw ie;
                            } catch (Exception e) {
                                fails++;
                                if (fails >= 3) {
                                    quit();
                                    say("Paused: the hub does not answer on the home Wi-Fi (" + e.getMessage() + ")");
                                }
                                sleep(10000L);
                            }
                        }
                    }
                } catch (InterruptedException e3) {
                }
            } catch (Exception e4) {
                try {
                    sleep(10000L);
                } catch (InterruptedException e5) {
                }
            }
        }
        quit();
    }

    private static void sleep(long j) throws InterruptedException {
        Thread.sleep(j);
    }

    private String pickModel(SharedPreferences sharedPreferences) {
        String string = sharedPreferences.getString("lend_model", "");
        File file = new File(getFilesDir(), "models");
        if (!string.isEmpty() && new File(file, string).isFile()) {
            return string;
        }
        File[] listFiles = file.listFiles();
        if (listFiles != null) {
            for (File file2 : listFiles) {
                if (file2.getName().endsWith(".gguf")) {
                    return file2.getName();
                }
            }
        }
        return "";
    }

    private String homeHub(SharedPreferences sharedPreferences) {
        try {
            JSONArray jSONArray = new JSONArray(sharedPreferences.getString("home", "[]"));
            for (int i = 0; i < jSONArray.length(); i++) {
                if (!jSONArray.optString(i).isEmpty()) {
                    return jSONArray.optString(i);
                }
            }
            return "";
        } catch (Exception e) {
            return "";
        }
    }

    private boolean onWifi() {
        try {
            ConnectivityManager connectivityManager = (ConnectivityManager) getSystemService("connectivity");
            NetworkCapabilities networkCapabilities = connectivityManager.getNetworkCapabilities(connectivityManager.getActiveNetwork());
            if (networkCapabilities == null) {
                return false;
            }
            if (!networkCapabilities.hasTransport(1)) {
                if (!networkCapabilities.hasTransport(3)) {
                    return false;
                }
            }
            return true;
        } catch (Exception e) {
            return false;
        }
    }

    private JSONObject beat(String str, int i, String str2, double d, int i2) throws Exception {
        String str3;
        String string = Settings.Secure.getString(getContentResolver(), "android_id");
        JSONObject jSONObject = new JSONObject();
        if (string == null) {
            string = "x";
        }
        jSONObject.put("id", "phone-" + string);
        jSONObject.put("name", (Build.MODEL == null ? "PHONE" : Build.MODEL.toUpperCase()).replaceAll("[^A-Z0-9 _-]", "").trim() + " (phone)");
        try {
            str3 = getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            str3 = "?";
        }
        jSONObject.put("neuron", "phone-" + str3);
        jSONObject.put("os", "Android " + Build.VERSION.RELEASE);
        jSONObject.put("arch", "arm64");
        jSONObject.put("work_on_battery", false);
        jSONObject.put("tags", new JSONArray().put("phone"));
        JSONObject jSONObject2 = new JSONObject();
        jSONObject2.put("role", "chat");
        jSONObject2.put("engine", "llama.cpp (phone)");
        jSONObject2.put("port", 18181);
        jSONObject2.put("path", "/v1");
        jSONObject2.put("models", new JSONArray().put(str2));
        jSONObject2.put("state", "ready");
        jSONObject2.put("busy", false);
        jSONObject2.put("max_jobs", 1);
        jSONObject2.put("ctx", 4096);
        jSONObject.put("roles", new JSONArray().put(jSONObject2));
        JSONObject jSONObject3 = new JSONObject();
        jSONObject3.put("ram_total", this.pm.ramGb());
        jSONObject3.put("battery", i2);
        jSONObject3.put("on_battery", false);
        jSONObject3.put("cpu_temp", d);
        jSONObject3.put("temp_src", "approx");
        jSONObject3.put("cpu_name", Build.HARDWARE);
        jSONObject3.put("gpus", new JSONArray());
        addHw(jSONObject3);
        File filesDir = getFilesDir();
        jSONObject3.put("disks", new JSONArray().put(new JSONObject().put("d", "P:").put("free", Math.round(filesDir.getUsableSpace() / 1.0E8d) / 10.0d).put("total", Math.round(filesDir.getTotalSpace() / 1.0E8d) / 10.0d)));
        jSONObject.put("hw", jSONObject3);
        jSONObject.put("actions", new JSONArray());
        JSONObject ph = new JSONObject();
        ph.put("model", str2);
        JSONArray ms = new JSONArray();
        File[] mf = new File(getFilesDir(), "models").listFiles();
        if (mf != null) for (File x : mf) if (x.getName().endsWith(".gguf")) ms.put(x.getName());
        ph.put("models", ms);
        ph.put("threads", PhoneModel.threads());
        if (!dlState.isEmpty()) ph.put("dl", new JSONObject().put("file", dlFile).put("state", dlState).put("done", dlDone).put("total", dlTotal).put("error", dlErr));
        jSONObject.put("extra", new JSONObject().put("phone", ph));
        HttpURLConnection httpURLConnection = (HttpURLConnection) new URL("http://" + str + ":" + i + "/neuron/beat").openConnection();
        httpURLConnection.setConnectTimeout(4000);
        httpURLConnection.setReadTimeout(8000);
        httpURLConnection.setRequestMethod("POST");
        httpURLConnection.setDoOutput(true);
        httpURLConnection.setRequestProperty("Content-Type", "application/json");
        httpURLConnection.setRequestProperty("User-Agent", "Local-Brain-Phone");
        OutputStream outputStream = httpURLConnection.getOutputStream();
        try {
            outputStream.write(jSONObject.toString().getBytes(StandardCharsets.UTF_8));
            if (outputStream != null) {
                outputStream.close();
            }
            if (httpURLConnection.getResponseCode() != 200) {
                throw new Exception("node door answered " + httpURLConnection.getResponseCode());
            }
            return new JSONObject(PhoneModel.read(httpURLConnection.getInputStream()));
        } finally {
        }
    }
}
