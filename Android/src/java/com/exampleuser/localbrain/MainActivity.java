package com.exampleuser.localbrain;

import android.app.Activity;
import android.app.KeyguardManager;
import android.app.PendingIntent;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.content.SharedPreferences;
import android.content.pm.PackageInstaller;
import android.content.pm.PackageManager;
import android.hardware.biometrics.BiometricPrompt;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.NetworkCapabilities;
import android.net.Uri;
import android.net.wifi.WifiManager;
import android.os.Build;
import android.os.Bundle;
import android.os.CancellationSignal;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.StrongBoxUnavailableException;
import android.security.keystore.UserNotAuthenticatedException;
import android.webkit.JavascriptInterface;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import com.exampleuser.localbrain.Lb2;
import com.exampleuser.localbrain.MainActivity;
import com.exampleuser.localbrain.PhoneModel;
import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.HttpURLConnection;
import java.net.InetAddress;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.PrivateKey;
import java.security.Signature;
import java.security.spec.ECGenParameterSpec;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import org.json.JSONArray;
import org.json.JSONObject;

/* loaded from: classes.dex */
public class MainActivity extends Activity {
    static final String ACT_INSTALLED = "com.exampleuser.localbrain.INSTALLED";
    static final String ALIAS = "lb2-device";
    static final int AUTH_REQ = 41;
    static final int PHOTO_REQ = 42;                       // 2.7.20: the Shifts tab's work-schedule photo
    private volatile String photoCb = null;
    private volatile Uri photoOut = null;
    private android.media.Ringtone ring;                  // 2.7.20: the status panel's wake alarm
    static final String TS_PKG = "com.tailscale.ipn";
    private BroadcastReceiver installRx;
    private PhoneModel pm;
    private SharedPreferences prefs;
    final java.util.ArrayList<Object[]> clips = new java.util.ArrayList<>();
    boolean clipBusy = false;

    // 2.7.26: plays the next queued voice clip (UI thread)
    void nextClip() {
        if (this.clips.isEmpty()) { this.clipBusy = false; return; }
        this.clipBusy = true;
        Object[] c = this.clips.remove(0);
        final byte[] wav = (byte[]) c[0];
        boolean tone = (Boolean) c[1];
        if (tone) {
            try {
                final android.media.ToneGenerator tg = new android.media.ToneGenerator(android.media.AudioManager.STREAM_ALARM, 90);
                tg.startTone(android.media.ToneGenerator.TONE_CDMA_ALERT_CALL_GUARD, 700);
                this.web.postDelayed(new Runnable() { @Override public void run() { tg.release(); } }, 1200);
            } catch (Exception e) { }
        }
        this.web.postDelayed(new Runnable() {
            @Override
            public void run() {
                try {
                    java.io.File f = new java.io.File(getCacheDir(), "lb-voice.wav");
                    try (java.io.FileOutputStream o = new java.io.FileOutputStream(f)) { o.write(wav); }
                    final android.media.MediaPlayer mp = new android.media.MediaPlayer();
                    mp.setAudioAttributes(new android.media.AudioAttributes.Builder().setUsage(android.media.AudioAttributes.USAGE_ALARM)
                        .setContentType(android.media.AudioAttributes.CONTENT_TYPE_SPEECH).build());
                    mp.setDataSource(f.getAbsolutePath());
                    mp.setOnCompletionListener(new android.media.MediaPlayer.OnCompletionListener() {
                        @Override public void onCompletion(android.media.MediaPlayer m) { m.release(); nextClip(); } });
                    mp.setOnErrorListener(new android.media.MediaPlayer.OnErrorListener() {
                        @Override public boolean onError(android.media.MediaPlayer m, int w, int x) { m.release(); nextClip(); return true; } });
                    mp.prepare();
                    mp.start();
                } catch (Exception e) { nextClip(); }
            }
        }, tone ? 900 : 0);
    }
    private volatile Lb2.Session session;
    private WebView web;
    private android.speech.tts.TextToSpeech tts;   // 2.7.19: spoken warnings on status panels
    private volatile int ttsState = 0;           // 0 not started, 1 starting, 2 ready, -1 no voice on this device
    private volatile String pendingLink = "";
    private final Runnable pmIdleStop = new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda4
        @Override // java.lang.Runnable
        public final void run() {
            MainActivity.this.m19lambda$new$0$comexampleuserlocalbrainMainActivity();
        }
    };

    /* renamed from: lambda$new$0$com-exampleuser-localbrain-MainActivity, reason: not valid java name */
    /* synthetic */ void m19lambda$new$0$comexampleuserlocalbrainMainActivity() {
        if (this.pm == null || LendService.active) {
            return;
        }
        PhoneModel.stop();
    }

    @Override // android.app.Activity
    protected void onCreate(Bundle bundle) {
        super.onCreate(bundle);
        this.prefs = getSharedPreferences("hub2", 0);
        if (this.prefs.getBoolean("lend", false) && !LendService.active) {
            try {
                LendService.start(this);
            } catch (Exception e) {
            }
        }
        getSharedPreferences("hub", 0).edit().clear().apply();
        takeLink(getIntent());
        listenInstall();
        this.pm = new PhoneModel(this, new PhoneModel.Say() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda5
            @Override // com.exampleuser.localbrain.PhoneModel.Say
            public final void say(String str, JSONObject jSONObject) {
                MainActivity.this.m22lambda$onCreate$2$comexampleuserlocalbrainMainActivity(str, jSONObject);
            }
        });
        this.web = new WebView(this);
        WebSettings settings = this.web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        this.web.setWebViewClient(new WebViewClient());
        this.web.setWebChromeClient(new WebChromeClient());
        this.web.addJavascriptInterface(new Bridge(), "LB");
        this.web.loadUrl("file:///android_asset/app.html");
        setContentView(this.web);
    }

    /* renamed from: lambda$onCreate$2$com-exampleuser-localbrain-MainActivity, reason: not valid java name */
    /* synthetic */ void m22lambda$onCreate$2$comexampleuserlocalbrainMainActivity(String str, JSONObject jSONObject) {
        final String str2 = "window.lbModel && lbModel(" + JSONObject.quote(str) + "," + jSONObject.toString() + ")";
        runOnUiThread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda2
            @Override // java.lang.Runnable
            public final void run() {
                MainActivity.this.m21lambda$onCreate$1$comexampleuserlocalbrainMainActivity(str2);
            }
        });
    }

    /* renamed from: lambda$onCreate$1$com-exampleuser-localbrain-MainActivity, reason: not valid java name */
    /* synthetic */ void m21lambda$onCreate$1$comexampleuserlocalbrainMainActivity(String str) {
        this.web.evaluateJavascript(str, null);
    }

    @Override // android.app.Activity
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        takeLink(intent);
        if (!this.pendingLink.isEmpty()) {
            this.web.evaluateJavascript("window.lbLink && lbLink()", null);
        }
    }

    @Override // android.app.Activity
    protected void onStop() {
        super.onStop();
        this.session = null;
        if (this.web != null) {
            this.web.postDelayed(this.pmIdleStop, 180000L);
        }
    }

    @Override // android.app.Activity
    protected void onDestroy() {
        if (this.pm != null && !LendService.active) {
            PhoneModel.stop();
        }
        if (this.installRx != null) {   // audit A59: never left registered
            try {
                unregisterReceiver(this.installRx);
            } catch (Exception e) {
            }
            this.installRx = null;
        }
        super.onDestroy();
    }

    @Override // android.app.Activity
    protected void onResume() {
        super.onResume();
        panelBars();
        if (this.web != null) {
            this.web.removeCallbacks(this.pmIdleStop);
            this.web.evaluateJavascript("window.lbResume && lbResume()", null);
        }
    }

    // 2.7.24: a status panel hides the system bars again whenever it comes back to the front (after Google sign-in,
    // Wi-Fi settings or a dialog), so the IR-remote board never gets stuck with the menu bar showing
    private void panelBars() {
        if (!(this.prefs.getBoolean("kiosk", false) || this.prefs.getBoolean("view_only", false))) return;
        getWindow().getDecorView().setSystemUiVisibility(android.view.View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | android.view.View.SYSTEM_UI_FLAG_FULLSCREEN
            | android.view.View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | android.view.View.SYSTEM_UI_FLAG_LAYOUT_STABLE | android.view.View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | android.view.View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
    }

    @Override // android.app.Activity
    public void onWindowFocusChanged(boolean hasFocus) {
        super.onWindowFocusChanged(hasFocus);
        if (hasFocus) panelBars();
    }

    private void takeLink(Intent intent) {
        Uri data = intent == null ? null : intent.getData();
        if (data == null || !"localbrain".equals(data.getScheme()) || !"pair".equals(data.getHost())) {
            return;
        }
        this.pendingLink = data.toString();
    }

    /* renamed from: lambda$onBackPressed$3$com-exampleuser-localbrain-MainActivity, reason: not valid java name */
    /* synthetic */ void m20xd41579f4(String str) {
        if ("true".equals(str)) {
            return;
        }
        super.onBackPressed();
    }

    @Override // android.app.Activity
    public void onBackPressed() {
        this.web.evaluateJavascript("window.goBack && goBack()", new ValueCallback() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda0
            @Override // android.webkit.ValueCallback
            public final void onReceiveValue(Object obj) {
                MainActivity.this.m20xd41579f4((String) obj);
            }
        });
    }

    /* JADX INFO: Access modifiers changed from: private */
    public void reply(String str, JSONObject jSONObject) {
        final String str2 = "window.lbReply(" + JSONObject.quote(str) + "," + jSONObject.toString() + ")";
        runOnUiThread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda7
            @Override // java.lang.Runnable
            public final void run() {
                MainActivity.this.m23lambda$reply$4$comexampleuserlocalbrainMainActivity(str2);
            }
        });
    }

    /* renamed from: lambda$reply$4$com-exampleuser-localbrain-MainActivity, reason: not valid java name */
    /* synthetic */ void m23lambda$reply$4$comexampleuserlocalbrainMainActivity(String str) {
        this.web.evaluateJavascript(str, null);
    }

    /* JADX INFO: Access modifiers changed from: private */
    public static JSONObject err(String str) {
        JSONObject jSONObject = new JSONObject();
        try {
            jSONObject.put("error", str);
        } catch (Exception e) {
        }
        return jSONObject;
    }

    /* JADX INFO: Access modifiers changed from: private */
    public static String http(String str, String str2, int i, int i2) throws Exception {
        HttpURLConnection httpURLConnection = (HttpURLConnection) new URL(str).openConnection();
        httpURLConnection.setConnectTimeout(i2);
        httpURLConnection.setReadTimeout(i);
        httpURLConnection.setRequestMethod("POST");
        httpURLConnection.setDoOutput(true);
        httpURLConnection.setRequestProperty("Content-Type", "application/json");
        byte[] bytes = str2.getBytes(StandardCharsets.UTF_8);
        httpURLConnection.setFixedLengthStreamingMode(bytes.length);
        OutputStream outputStream = httpURLConnection.getOutputStream();
        try {
            outputStream.write(bytes);
            if (outputStream != null) {
                outputStream.close();
            }
            int responseCode = httpURLConnection.getResponseCode();
            InputStream inputStream = responseCode < 400 ? httpURLConnection.getInputStream() : httpURLConnection.getErrorStream();
            ByteArrayOutputStream byteArrayOutputStream = new ByteArrayOutputStream();
            if (inputStream != null) {
                byte[] bArr = new byte[8192];
                while (true) {
                    int read = inputStream.read(bArr);
                    if (read <= 0) {
                        break;
                    }
                    byteArrayOutputStream.write(bArr, 0, read);
                }
                inputStream.close();
            }
            String byteArrayOutputStream2 = byteArrayOutputStream.toString("UTF-8");
            if (responseCode >= 400) {
                String str3 = "the hub answered " + responseCode;
                try {
                    str3 = new JSONObject(byteArrayOutputStream2).optString("error", str3);
                } catch (Exception e) {
                }
                throw new HubError(responseCode, str3);
            }
            return byteArrayOutputStream2;
        } catch (Throwable th) {
            if (outputStream != null) {
                try {
                    outputStream.close();
                } catch (Throwable th2) {
                    th.addSuppressed(th2);
                }
            }
            throw th;
        }
    }

    static class HubError extends Exception {
        final int code;

        HubError(int i, String str) {
            super(str);
            this.code = i;
        }
    }

    /* JADX INFO: Access modifiers changed from: private */
    public boolean deviceSecure() {
        KeyguardManager keyguardManager = (KeyguardManager) getSystemService("keyguard");
        return keyguardManager != null && keyguardManager.isDeviceSecure();
    }

    /* JADX INFO: Access modifiers changed from: private */
    public String makeKey(boolean kiosk) throws Exception {
        String str = "AndroidKeyStore";
        KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
        Exception e = null;
        keyStore.load(null);
        if (keyStore.containsAlias(ALIAS)) {
            keyStore.deleteEntry(ALIAS);
        }
        boolean[] zArr = {true, false};
        for (int i = 0; i < 2; i++) {
            boolean z = zArr[i];
            try {
                // Dec 6 (2.7.8): a status panel (kiosk) key still lives in the security chip and never leaves it, but needs no
                // fingerprint / PIN. The hub only takes such a key with a "status panel" code, and then the device is view-only.
                KeyGenParameterSpec.Builder userAuthenticationRequired = new KeyGenParameterSpec.Builder(ALIAS, 4).setAlgorithmParameterSpec(new ECGenParameterSpec("secp256r1")).setDigests("SHA-256").setUserAuthenticationRequired(!kiosk);
                if (kiosk) {
                    // no user authentication
                } else if (Build.VERSION.SDK_INT >= 30) {
                    userAuthenticationRequired.setUserAuthenticationParameters(300, 3);
                } else {
                    userAuthenticationRequired.setUserAuthenticationValidityDurationSeconds(300);
                }
                if (z) {
                    userAuthenticationRequired.setIsStrongBoxBacked(true);
                }
                KeyPairGenerator keyPairGenerator = KeyPairGenerator.getInstance("EC", str);
                keyPairGenerator.initialize(userAuthenticationRequired.build());
                keyPairGenerator.generateKeyPair();
                this.prefs.edit().putBoolean("strongbox", z).apply();
                return Lb2.b64(keyStore.getCertificate(ALIAS).getPublicKey().getEncoded());
            } catch (StrongBoxUnavailableException e2) {
                e = e2;
            } catch (Exception e3) {
                if (!z) {
                    throw e3;
                }
                e = e3;
            }
        }
        throw e;
    }

    /* JADX INFO: Access modifiers changed from: private */
    public byte[] signChip(byte[] bArr) throws Exception {
        for (int i = 0; i < 2; i++) {
            try {
                KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
                keyStore.load(null);
                PrivateKey privateKey = (PrivateKey) keyStore.getKey(ALIAS, null);
                if (privateKey == null) {
                    throw new Exception("this phone has no key yet: pair it again");
                }
                Signature signature = Signature.getInstance("SHA256withECDSA");
                signature.initSign(privateKey);
                signature.update(bArr);
                return signature.sign();
            } catch (UserNotAuthenticatedException e) {
                if (i == 1 || !askOwner()) {
                    throw new Exception("locked: fingerprint or PIN needed");
                }
            }
        }
        throw new Exception("locked");
    }

    // audit A55 (Nov 26): one fingerprint prompt at a time, each with its own latch (several requests after coming back to the
    // front used to stack 2-3 prompts that shared one latch, and one request hung for 3 minutes). A prompt the owner just
    // cancelled is not shown again straight away for the requests that were waiting behind it.
    static final class AuthWait {
        final CountDownLatch latch = new CountDownLatch(1);
        volatile boolean ok;
    }
    private final Object authLock = new Object();
    private final Object sessionLock = new Object();
    private volatile AuthWait authWait;
    private volatile long authFailAt;

    private boolean askOwner() throws InterruptedException {
        synchronized (this.authLock) {
            if (System.currentTimeMillis() - this.authFailAt < 5000L) {
                return false;
            }
            final AuthWait w = new AuthWait();
            this.authWait = w;
            runOnUiThread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda3
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.this.m18lambda$askOwner$5$comexampleuserlocalbrainMainActivity(w);
                }
            });
            w.latch.await(3L, TimeUnit.MINUTES);
            this.authWait = null;
            if (!w.ok) {
                this.authFailAt = System.currentTimeMillis();
            }
            return w.ok;
        }
    }

    /* renamed from: lambda$askOwner$5$com-exampleuser-localbrain-MainActivity, reason: not valid java name */
    /* synthetic */ void m18lambda$askOwner$5$comexampleuserlocalbrainMainActivity(final AuthWait w) {
        try {
            if (Build.VERSION.SDK_INT >= 29) {
                BiometricPrompt.Builder subtitle = new BiometricPrompt.Builder(this).setTitle("Unlock Local-Brain").setSubtitle("Your fingerprint or the phone's PIN");
                if (Build.VERSION.SDK_INT >= 30) {
                    subtitle.setAllowedAuthenticators(32783);
                } else {
                    subtitle.setDeviceCredentialAllowed(true);
                }
                subtitle.build().authenticate(new CancellationSignal(), getMainExecutor(), new BiometricPrompt.AuthenticationCallback() { // from class: com.exampleuser.localbrain.MainActivity.1
                    @Override // android.hardware.biometrics.BiometricPrompt.AuthenticationCallback
                    public void onAuthenticationSucceeded(BiometricPrompt.AuthenticationResult authenticationResult) {
                        w.ok = true;
                        w.latch.countDown();
                    }

                    @Override // android.hardware.biometrics.BiometricPrompt.AuthenticationCallback
                    public void onAuthenticationError(int i, CharSequence charSequence) {
                        w.latch.countDown();
                    }
                });
                return;
            }
            KeyguardManager keyguardManager = (KeyguardManager) getSystemService("keyguard");
            Intent createConfirmDeviceCredentialIntent = keyguardManager == null ? null : keyguardManager.createConfirmDeviceCredentialIntent("Unlock Local-Brain", "Your PIN, pattern or password");
            if (createConfirmDeviceCredentialIntent == null) {
                w.latch.countDown();
            } else {
                startActivityForResult(createConfirmDeviceCredentialIntent, AUTH_REQ);
            }
        } catch (Exception e) {
            w.latch.countDown();
        }
    }

    @Override // android.app.Activity
    protected void onActivityResult(int i, int i2, Intent intent) {
        if (i == PHOTO_REQ) { photoDone(i2, intent); return; }
        AuthWait w = this.authWait;
        if (i != AUTH_REQ || w == null) {
            super.onActivityResult(i, i2, intent);
        } else {
            w.ok = i2 == -1;
            w.latch.countDown();
        }
    }

    /* JADX INFO: Access modifiers changed from: private */
    public boolean onWifi() {
        ConnectivityManager connectivityManager = (ConnectivityManager) getSystemService("connectivity");
        if (connectivityManager == null) {
            return false;
        }
        for (Network network : connectivityManager.getAllNetworks()) {
            NetworkCapabilities networkCapabilities = connectivityManager.getNetworkCapabilities(network);
            if (networkCapabilities != null && networkCapabilities.hasTransport(1)) {
                return true;
            }
        }
        return false;
    }

    /* JADX INFO: Access modifiers changed from: private */
    public boolean vpnOn() {
        ConnectivityManager connectivityManager = (ConnectivityManager) getSystemService("connectivity");
        if (connectivityManager == null) {
            return false;
        }
        for (Network network : connectivityManager.getAllNetworks()) {
            NetworkCapabilities networkCapabilities = connectivityManager.getNetworkCapabilities(network);
            if (networkCapabilities != null && networkCapabilities.hasTransport(4)) {
                return true;
            }
        }
        return false;
    }

    /* JADX INFO: Access modifiers changed from: private */
    public boolean tailscaleInstalled() {
        try {
            getPackageManager().getPackageInfo(TS_PKG, 0);
            return true;
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
    }

    private List<String[]> hosts(boolean z) {
        ArrayList<String[]> arrayList = new ArrayList();
        int i = this.prefs.getInt("port", 8193);
        ArrayList arrayList2 = new ArrayList();
        try {
            JSONArray jSONArray = new JSONArray(this.prefs.getString("home", "[]"));
            for (int i2 = 0; i2 < jSONArray.length(); i2++) {
                if (!jSONArray.optString(i2).isEmpty()) {
                    arrayList2.add(new String[]{jSONArray.optString(i2), "home"});
                }
            }
        } catch (Exception e) {
        }
        String string = this.prefs.getString("away", "");
        // 2.7.22: a status panel lives on the home Wi-Fi only: never try the away (Tailscale) address
        String[] strArr = string.isEmpty() || this.prefs.getBoolean("kiosk", false) || this.prefs.getBoolean("view_only", false) ? null : new String[]{string, "away"};
        if (z) {
            if (strArr != null) {
                arrayList.add(strArr);
            }
        } else if (onWifi()) {
            arrayList.addAll(arrayList2);
            if (strArr != null) {
                arrayList.add(strArr);
            }
        } else {
            if (strArr != null) {
                arrayList.add(strArr);
            }
            arrayList.addAll(arrayList2);
        }
        for (String[] strArr2 : arrayList) {
            if (!strArr2[0].contains(":")) {
                strArr2[0] = strArr2[0] + ":" + i;
            }
        }
        return arrayList;
    }

    private Lb2.Session newSession(String str) throws Exception {
        Lb2.Hello helloStart = Lb2.helloStart(this.prefs.getString("device", ""), new Lb2.Signer() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda1
            @Override // com.exampleuser.localbrain.Lb2.Signer
            public final byte[] sign(byte[] bArr) throws Exception {
                byte[] signChip;
                signChip = MainActivity.this.signChip(bArr);
                return signChip;
            }
        }, System.currentTimeMillis() / 1000.0d);
        JSONObject jSONObject = new JSONObject(http("http://" + str + "/hello2", helloStart.body, 20000, 4000));
        return Lb2.helloFinish(helloStart, jSONObject.getString("h"), jSONObject.getString("sid"), jSONObject.getString("sig"), this.prefs.getString("hub_n", ""), this.prefs.getInt("hub_e", 65537), jSONObject.optLong("exp", 1800L));
    }

    private JSONObject send(String str, Lb2.Session session, String str2, String str3, int i) throws Exception {
        long next = session.next();
        String q = Lb2.q(str2);
        if (str3 == null || str3.isEmpty()) {
            str3 = "{}";
        }
        JSONObject jSONObject = new JSONObject(new String(Lb2.open(session.s2c, Lb2.nonce(next), Lb2.unb64(new JSONObject(http("http://" + str + "/lb2", "{\"sid\":" + Lb2.q(session.sid) + ",\"n\":" + next + ",\"c\":" + Lb2.q(Lb2.b64(Lb2.seal(session.c2s, Lb2.nonce(next), ("{\"op\":" + q + ",\"args\":" + str3 + "}").getBytes(StandardCharsets.UTF_8), session.sid.getBytes(StandardCharsets.UTF_8)))) + "}", i, 4000)).getString("c")), (session.sid + "/r").getBytes(StandardCharsets.UTF_8)), StandardCharsets.UTF_8));
        if (jSONObject.optLong("n") != next) {
            throw new Exception("answer for another request");
        }
        JSONObject optJSONObject = jSONObject.optJSONObject("res");
        return optJSONObject == null ? new JSONObject() : optJSONObject;
    }

    /* JADX INFO: Access modifiers changed from: private */
    public JSONObject request(String str, String str2, boolean z) throws Exception {
        if (this.prefs.getString("device", "").isEmpty()) {
            throw new Exception("not paired");
        }
        int i = "chat".equals(str) ? 300000 : 25000;
        String str3 = "the hub did not answer";
        for (String[] strArr : hosts(z)) {
            for (int i2 = 0; i2 < 2; i2++) {
                try {
                    Lb2.Session session = this.session;
                    if (session == null || session.exp < System.currentTimeMillis()) {
                        synchronized (this.sessionLock) {   // audit A55: the first request opens the session, the others use it
                            session = this.session;
                            if (session == null || session.exp < System.currentTimeMillis()) {
                                session = newSession(strArr[0]);
                                this.session = session;
                            }
                        }
                    }
                    JSONObject send = send(strArr[0], session, str, str2, i);
                    send.put("_via", strArr[1]);
                    send.put("_host", strArr[0]);       // Dec 9 (Screens): the address that answered, so a Screens link uses the same way in
                    if ("hello".equals(str)) {
                        learn(send);
                    }
                    return send;
                } catch (HubError e) {
                    if (e.code == 401 && (("session".equals(e.getMessage()) || "refused".equals(e.getMessage())) && i2 == 0)) {
                        this.session = null;
                    } else {
                        if (e.code == 401 && "revoked".equals(e.getMessage())) {
                            throw new Exception("this phone was removed on the hub: pair it again");
                        }
                        str3 = e.getMessage();
                    }
                } catch (Exception e2) {
                    String exc = e2.getMessage() == null ? e2.toString() : e2.getMessage();
                    if (exc.startsWith("locked") || exc.contains("not your hub")) {
                        throw e2;
                    }
                    // audit A53 (Nov 23): when the READ timed out or the answer broke off, the hub already has the request -
                    // sending it again ran chats and queue jobs twice. Only a request that never got through is tried again.
                    String low = exc.toLowerCase();
                    if ((e2 instanceof java.net.SocketTimeoutException && !low.contains("connect")) || low.contains("unexpected end of stream")) {
                        throw new Exception("the hub got this but the answer did not come back (" + exc + "). It was not sent again - look on the hub before trying once more.");
                    }
                    str3 = exc;
                }
            }
        }
        throw new Exception(str3);
    }

    private void learn(JSONObject jSONObject) {
        SharedPreferences.Editor edit = this.prefs.edit();
        JSONArray optJSONArray = jSONObject.optJSONArray("home");
        if (optJSONArray != null && optJSONArray.length() > 0) {
            edit.putString("home", optJSONArray.toString());
        }
        String optString = jSONObject.optString("away", "");
        if (!optString.isEmpty()) {
            edit.putString("away", optString);
        }
        edit.apply();
    }

    long myCode() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).getLongVersionCode();
        } catch (Exception e) {
            return 0L;
        }
    }

    String myName() {
        try {
            return getPackageManager().getPackageInfo(getPackageName(), 0).versionName;
        } catch (Exception e) {
            return "?";
        }
    }

    /* JADX INFO: Access modifiers changed from: private */
    public void updateSay(String str, String str2) {
        final String str3 = "window.lbUpdate && lbUpdate(" + JSONObject.quote(str) + "," + JSONObject.quote(str2) + ")";
        runOnUiThread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$$ExternalSyntheticLambda6
            @Override // java.lang.Runnable
            public final void run() {
                MainActivity.this.m24lambda$updateSay$6$comexampleuserlocalbrainMainActivity(str3);
            }
        });
    }

    /* renamed from: lambda$updateSay$6$com-exampleuser-localbrain-MainActivity, reason: not valid java name */
    /* synthetic */ void m24lambda$updateSay$6$comexampleuserlocalbrainMainActivity(String str) {
        this.web.evaluateJavascript(str, null);
    }

    /* JADX INFO: Access modifiers changed from: private */
    public void doUpdate() {
        try {
            JSONObject request = request("app", "{\"code\":" + myCode() + ",\"name\":" + Lb2.q(myName()) + "}", false);
            if (request.optLong("code", 0L) <= myCode()) {
                updateSay("none", "This phone already has the newest app (" + myName() + ").");
                return;
            }
            if (!getPackageManager().canRequestPackageInstalls()) {
                updateSay("allow", "Allow Local-Brain to install updates first.");
                return;
            }
            int i = request.getInt("chunks");
            long j = request.getLong("size");
            if (j <= 0 || j > 62914560) {
                throw new Exception("the update has an odd size");
            }
            ByteArrayOutputStream byteArrayOutputStream = new ByteArrayOutputStream();
            for (int i2 = 0; i2 < i; i2++) {
                updateSay("download", "Downloading " + request.optString("name") + ": " + ((i2 * 100) / i) + "%");
                JSONObject request2 = request("app_chunk", "{\"i\":" + i2 + "}", false);
                if (request2.has("error")) {
                    throw new Exception(request2.getString("error"));
                }
                byteArrayOutputStream.write(Lb2.unb64(request2.getString("data")));
            }
            byte[] byteArray = byteArrayOutputStream.toByteArray();
            StringBuilder sb = new StringBuilder();
            for (byte b : MessageDigest.getInstance("SHA-256").digest(byteArray)) {
                sb.append(String.format("%02x", Integer.valueOf(b & 255)));
            }
            if (byteArray.length != j || !sb.toString().equals(request.optString("sha256"))) {
                throw new Exception("the download does not match what the hub said: not installed");
            }
            updateSay("install", "Android asks to install " + request.optString("name") + ": tap Install (or Update).");
            PackageInstaller packageInstaller = getPackageManager().getPackageInstaller();
            PackageInstaller.SessionParams sessionParams = new PackageInstaller.SessionParams(1);
            sessionParams.setAppPackageName(getPackageName());
            int createSession = packageInstaller.createSession(sessionParams);
            // audit A60 (Nov 26): the decompiler left empty finally blocks, so a failed update kept its 12+ MB staged session
            // until a reboot. Now the stream and session are always closed, and a session that was not committed is abandoned.
            boolean committed = false;
            PackageInstaller.Session openSession = packageInstaller.openSession(createSession);
            try {
                try (OutputStream openWrite = openSession.openWrite("local-brain.apk", 0L, byteArray.length)) {
                    openWrite.write(byteArray);
                    openSession.fsync(openWrite);
                }
                this.installSession = createSession;
                openSession.commit(PendingIntent.getBroadcast(this, createSession, new Intent(ACT_INSTALLED).setPackage(getPackageName()), (Build.VERSION.SDK_INT >= 31 ? 33554432 : 0) | 134217728).getIntentSender());
                committed = true;
            } finally {
                if (!committed) {
                    this.installSession = -1;
                    try {
                        openSession.abandon();
                    } catch (Exception e2) {
                    }
                }
                openSession.close();
            }
        } catch (Exception e) {
            updateSay("error", e.getMessage() == null ? e.toString() : e.getMessage());
        }
    }

    private void listenInstall() {
        if (this.installRx != null) {
            return;
        }
        this.installRx = new BroadcastReceiver() { // from class: com.exampleuser.localbrain.MainActivity.2
            @Override // android.content.BroadcastReceiver
            public void onReceive(Context context, Intent intent) {
                // audit A59 (Nov 26): only the answer for the update THIS app just committed counts, and the "confirm" screen it
                // carries is opened only if it belongs to a system app (the package installer). Another app can no longer make
                // Local-Brain open an install prompt or show "Updated." on Android 9-12, where the receiver could not be private.
                int sid = intent.getIntExtra("android.content.pm.extra.SESSION_ID", -2);
                if (sid < 0 || sid != MainActivity.this.installSession) {
                    return;
                }
                int intExtra = intent.getIntExtra("android.content.pm.extra.STATUS", -999);
                if (intExtra == -1) {
                    Intent intent2 = (Intent) intent.getParcelableExtra("android.intent.extra.INTENT");
                    if (intent2 != null && MainActivity.this.fromSystemApp(intent2)) {
                        intent2.addFlags(268435456);
                        MainActivity.this.startActivity(intent2);
                        return;
                    }
                    return;
                }
                MainActivity.this.installSession = -1;
                if (intExtra != 0) {
                    MainActivity.this.updateSay("error", "Not installed: " + intent.getStringExtra("android.content.pm.extra.STATUS_MESSAGE"));
                    return;
                }
                MainActivity.this.updateSay("done", "Updated.");
            }
        };
        IntentFilter intentFilter = new IntentFilter(ACT_INSTALLED);
        if (Build.VERSION.SDK_INT < 33) {
            // audit A59: below Android 13 a runtime receiver cannot be made private, so only senders holding this app's own
            // signature permission get through (the installer's answer is sent with this app's identity: our PendingIntent)
            registerReceiver(this.installRx, intentFilter, getPackageName() + ".INSTALL_STATUS", null);
        } else {
            registerReceiver(this.installRx, intentFilter, 4);
        }
    }

    private volatile int installSession = -1;

    /* audit A59: the activity an install answer asks us to open must belong to a system app */
    boolean fromSystemApp(Intent intent) {
        try {
            android.content.ComponentName cn = intent.resolveActivity(getPackageManager());
            if (cn == null) {
                return false;
            }
            int flags = getPackageManager().getApplicationInfo(cn.getPackageName(), 0).flags;
            return (flags & 1) != 0;   // ApplicationInfo.FLAG_SYSTEM
        } catch (Exception e) {
            return false;
        }
    }

    // ---------------------------------------------------------------- 2.7.20: work-schedule photo (Shifts tab)
    // The camera app writes the full-size photo into a MediaStore entry this app made (no camera or storage permission needed on
    // Android 10+); the app reads it back, turns it upright, shrinks it to 1600 px, sends it as JPEG and deletes the entry again.
    void photoStart(String src, String cb) {
        if (this.photoCb != null) { reply(cb, err("a photo is already being taken")); return; }
        try {
            Intent it;
            if ("camera".equals(src)) {
                if (Build.VERSION.SDK_INT < 29) { reply(cb, err("the camera button needs Android 10 or newer: use Pick photo")); return; }
                android.content.ContentValues cv = new android.content.ContentValues();
                cv.put(android.provider.MediaStore.Images.Media.DISPLAY_NAME, "lb-schedule-" + System.currentTimeMillis() + ".jpg");
                cv.put(android.provider.MediaStore.Images.Media.MIME_TYPE, "image/jpeg");
                cv.put(android.provider.MediaStore.Images.Media.RELATIVE_PATH, "Pictures/Local-Brain");
                this.photoOut = getContentResolver().insert(android.provider.MediaStore.Images.Media.EXTERNAL_CONTENT_URI, cv);
                if (this.photoOut == null) { reply(cb, err("could not make room for the photo")); return; }
                it = new Intent(android.provider.MediaStore.ACTION_IMAGE_CAPTURE);
                it.putExtra(android.provider.MediaStore.EXTRA_OUTPUT, this.photoOut);
                it.addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
            } else {
                this.photoOut = null;
                it = new Intent(Intent.ACTION_GET_CONTENT); it.setType("image/*"); it.addCategory(Intent.CATEGORY_OPENABLE);
            }
            this.photoCb = cb;
            startActivityForResult(it, PHOTO_REQ);
        } catch (Exception e) {
            this.photoCb = null; dropPhotoOut();
            reply(cb, err("no camera app answered: " + e.getClass().getSimpleName()));
        }
    }
    private void dropPhotoOut() {
        Uri u = this.photoOut; this.photoOut = null;
        if (u != null) { try { getContentResolver().delete(u, null, null); } catch (Exception e) { } }
    }
    private void photoDone(final int code, final Intent data) {
        final String cb = this.photoCb; this.photoCb = null;
        final Uri out = this.photoOut;
        if (cb == null) { dropPhotoOut(); return; }
        if (code != -1) { dropPhotoOut(); JSONObject o = new JSONObject(); try { o.put("cancel", true); } catch (Exception e) { } reply(cb, o); return; }
        final Uri src = out != null ? out : (data == null ? null : data.getData());
        new Thread(new Runnable() {
            @Override
            public void run() {
                try {
                    if (src == null) throw new Exception("no photo came back");
                    reply(cb, photoJpeg(src, 1600));
                } catch (Exception e) {
                    reply(cb, err("could not read the photo: " + (e.getMessage() == null ? e.getClass().getSimpleName() : e.getMessage())));
                } finally { if (out != null) dropPhotoOut(); }
            }
        }).start();
    }
    private JSONObject photoJpeg(Uri u, int max) throws Exception {
        android.content.ContentResolver cr = getContentResolver();
        android.graphics.BitmapFactory.Options op = new android.graphics.BitmapFactory.Options(); op.inJustDecodeBounds = true;
        try (InputStream in = cr.openInputStream(u)) { android.graphics.BitmapFactory.decodeStream(in, null, op); }
        if (op.outWidth <= 0) throw new Exception("not a picture");
        int sample = 1; while (Math.max(op.outWidth, op.outHeight) / (sample * 2) >= max) sample *= 2;
        android.graphics.BitmapFactory.Options o2 = new android.graphics.BitmapFactory.Options(); o2.inSampleSize = sample;
        android.graphics.Bitmap b;
        try (InputStream in = cr.openInputStream(u)) { b = android.graphics.BitmapFactory.decodeStream(in, null, o2); }
        if (b == null) throw new Exception("not a picture");
        int rot = 0;
        try (InputStream in = cr.openInputStream(u)) {
            int ori = new android.media.ExifInterface(in).getAttributeInt(android.media.ExifInterface.TAG_ORIENTATION, 1);
            rot = ori == 6 ? 90 : ori == 3 ? 180 : ori == 8 ? 270 : 0;
        } catch (Exception e) { }
        float sc = Math.min(1f, (float) max / Math.max(b.getWidth(), b.getHeight()));
        android.graphics.Matrix m = new android.graphics.Matrix(); m.postScale(sc, sc); if (rot != 0) m.postRotate(rot);
        android.graphics.Bitmap r = android.graphics.Bitmap.createBitmap(b, 0, 0, b.getWidth(), b.getHeight(), m, true);
        ByteArrayOutputStream bo = new ByteArrayOutputStream();
        r.compress(android.graphics.Bitmap.CompressFormat.JPEG, 85, bo);
        JSONObject o = new JSONObject();
        o.put("data", android.util.Base64.encodeToString(bo.toByteArray(), android.util.Base64.NO_WRAP));
        o.put("w", r.getWidth()); o.put("h", r.getHeight());
        return o;
    }

    // ---------------------------------------------------------------- 2.7.20: wake alarm (status panel; the voice is LB.say from 2.7.19)
    // Both play on the ALARM stream, so they sound although the panel mutes media, system and notification sounds (2.7.13).
    private android.media.AudioAttributes alarmAttrs() {
        return new android.media.AudioAttributes.Builder().setUsage(android.media.AudioAttributes.USAGE_ALARM)
            .setContentType(android.media.AudioAttributes.CONTENT_TYPE_SONIFICATION).build();
    }
    private void alarmVolumeUp() {
        try {
            android.media.AudioManager am = (android.media.AudioManager) getSystemService(Context.AUDIO_SERVICE);
            int mx = am.getStreamMaxVolume(android.media.AudioManager.STREAM_ALARM);
            if (am.getStreamVolume(android.media.AudioManager.STREAM_ALARM) < mx * 6 / 10) am.setStreamVolume(android.media.AudioManager.STREAM_ALARM, mx * 7 / 10, 0);
        } catch (Exception e) { }
    }
    void alarmRing(boolean on) {
        try {
            if (this.ring != null) { this.ring.stop(); this.ring = null; }
            if (!on) return;
            alarmVolumeUp();
            Uri u = android.media.RingtoneManager.getDefaultUri(android.media.RingtoneManager.TYPE_ALARM);
            if (u == null) u = android.media.RingtoneManager.getDefaultUri(android.media.RingtoneManager.TYPE_RINGTONE);
            this.ring = android.media.RingtoneManager.getRingtone(this, u);
            if (this.ring == null) return;
            this.ring.setAudioAttributes(alarmAttrs());
            this.ring.setLooping(true);
            this.ring.play();
        } catch (Exception e) { }
    }

    /* JADX INFO: Access modifiers changed from: private */
    class Bridge {
        private Bridge() {
        }

        @JavascriptInterface
        public String settings() {
            JSONObject jSONObject = new JSONObject();
            try {
                jSONObject.put("paired", !MainActivity.this.prefs.getString("device", "").isEmpty());
                jSONObject.put("hub", MainActivity.this.prefs.getString("hub", ""));
                jSONObject.put("hub_code", MainActivity.this.prefs.getString("hub_code", ""));
                jSONObject.put("home", new JSONArray(MainActivity.this.prefs.getString("home", "[]")));
                jSONObject.put("away", MainActivity.this.prefs.getString("away", ""));
                jSONObject.put("port", MainActivity.this.prefs.getInt("port", 8193));
                jSONObject.put("device", MainActivity.this.prefs.getString("device", ""));
                jSONObject.put("strongbox", MainActivity.this.prefs.getBoolean("strongbox", false));
                jSONObject.put("setup", new JSONObject(MainActivity.this.prefs.getString("setup", "{}")));
                jSONObject.put("secure", MainActivity.this.deviceSecure());
                jSONObject.put("wifi", MainActivity.this.onWifi());
                jSONObject.put("vpn", MainActivity.this.vpnOn());
                jSONObject.put("tailscale", MainActivity.this.tailscaleInstalled());
                jSONObject.put("version", MainActivity.this.myName());
                jSONObject.put("kiosk", MainActivity.this.prefs.getBoolean("kiosk", false));
                jSONObject.put("view_only", MainActivity.this.prefs.getBoolean("view_only", false));
            } catch (Exception e) {
            }
            return jSONObject.toString();
        }

        @JavascriptInterface
        public void setSetup(String str) {
            SharedPreferences.Editor edit = MainActivity.this.prefs.edit();
            if (str == null) {
                str = "{}";
            }
            edit.putString("setup", str).apply();
        }

        @JavascriptInterface
        public String takeLink() {
            String str = MainActivity.this.pendingLink;
            MainActivity.this.pendingLink = "";
            return str;
        }

        @JavascriptInterface
        public void setAway(String str) {
            MainActivity.this.prefs.edit().putString("away", str == null ? "" : str.trim()).apply();
        }

        @JavascriptInterface
        public void forget() {
            MainActivity.this.session = null;
            MainActivity.this.prefs.edit().clear().apply();
            try {
                KeyStore keyStore = KeyStore.getInstance("AndroidKeyStore");
                keyStore.load(null);
                keyStore.deleteEntry(MainActivity.ALIAS);
            } catch (Exception e) {
            }
        }

        // Dec 9 (Screens): open a PC's screen in the phone's browser. Only a one-use Screens link from the hub
        // (http(s)://<hub>:<port>/lb-open?t=...) is opened; anything else is refused.
        @JavascriptInterface
        public boolean openScreen(String url) {
            try {
                Uri u = Uri.parse(url == null ? "" : url);
                String sc = u.getScheme();
                if (!("http".equals(sc) || "https".equals(sc)) || u.getHost() == null || u.getPort() <= 0) return false;
                if (!"/lb-open".equals(u.getPath()) || u.getQueryParameter("t") == null || u.getQueryParameter("t").length() < 20) return false;
                Intent it = new Intent(Intent.ACTION_VIEW, u);
                it.addCategory(Intent.CATEGORY_BROWSABLE);
                MainActivity.this.startActivity(it);
                return true;
            } catch (Exception e) {
                return false;
            }
        }

        @JavascriptInterface
        public void openLockSettings() {
            MainActivity.this.startActivity(new Intent("android.settings.SECURITY_SETTINGS"));
        }

        // 2.7.22: for the status panel's offline bar: is this board on Wi-Fi / Ethernet, and its own address (no permission needed)
        @JavascriptInterface
        public String netInfo() {
            JSONObject o = new JSONObject();
            try {
                ConnectivityManager cm = (ConnectivityManager) MainActivity.this.getSystemService("connectivity");
                boolean wifi = false, eth = false; String ip = "";
                for (Network n : cm.getAllNetworks()) {
                    NetworkCapabilities c = cm.getNetworkCapabilities(n);
                    if (c == null) continue;
                    boolean w = c.hasTransport(NetworkCapabilities.TRANSPORT_WIFI), e = c.hasTransport(NetworkCapabilities.TRANSPORT_ETHERNET);
                    wifi |= w; eth |= e;
                    if ((w || e) && ip.isEmpty()) {
                        android.net.LinkProperties lp = cm.getLinkProperties(n);
                        if (lp != null) for (android.net.LinkAddress la : lp.getLinkAddresses()) {
                            if (la.getAddress() instanceof java.net.Inet4Address) { ip = la.getAddress().getHostAddress(); break; }
                        }
                    }
                }
                o.put("wifi", wifi); o.put("eth", eth); o.put("ip", ip);
            } catch (Exception e) { }
            return o.toString();
        }

        @JavascriptInterface
        public void openWifiSettings() {
            MainActivity.this.startActivity(new Intent("android.settings.WIFI_SETTINGS"));
        }

        @JavascriptInterface
        public void openTailscale() {
            Intent launchIntentForPackage = MainActivity.this.getPackageManager().getLaunchIntentForPackage(MainActivity.TS_PKG);
            if (launchIntentForPackage != null) {
                MainActivity.this.startActivity(launchIntentForPackage);
                return;
            }
            try {
                MainActivity.this.startActivity(new Intent("android.intent.action.VIEW", Uri.parse("market://details?id=com.tailscale.ipn")));
            } catch (Exception e) {
                MainActivity.this.startActivity(new Intent("android.intent.action.VIEW", Uri.parse("https://play.google.com/store/apps/details?id=com.tailscale.ipn")));
            }
        }

        @JavascriptInterface
        public void discover(final String str) {
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda8
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m26xbfa465fd(str);
                }
            }).start();
        }

        /* renamed from: lambda$discover$0$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m26xbfa465fd(String str) {
            WifiManager wifiManager = (WifiManager) MainActivity.this.getApplicationContext().getSystemService("wifi");
            WifiManager.MulticastLock createMulticastLock = wifiManager != null ? wifiManager.createMulticastLock("lb") : null;
            try {
                try {
                    DatagramSocket datagramSocket = new DatagramSocket();
                    if (createMulticastLock != null) {
                        try {
                            createMulticastLock.acquire();
                        } catch (Throwable th) {
                            try {
                                datagramSocket.close();
                            } catch (Throwable th2) {
                                th.addSuppressed(th2);
                            }
                            throw th;
                        }
                    }
                    boolean z = true;
                    datagramSocket.setBroadcast(true);
                    datagramSocket.setSoTimeout(2500);
                    byte[] bytes = "NEURON?".getBytes(StandardCharsets.US_ASCII);
                    datagramSocket.send(new DatagramPacket(bytes, bytes.length, InetAddress.getByName("255.255.255.255"), 8191));
                    DatagramPacket datagramPacket = new DatagramPacket(new byte[256], 256);
                    datagramSocket.receive(datagramPacket);
                    String str2 = new String(datagramPacket.getData(), 0, datagramPacket.getLength(), StandardCharsets.US_ASCII);
                    JSONObject jSONObject = new JSONObject();
                    jSONObject.put("ip", datagramPacket.getAddress().getHostAddress());
                    int indexOf = str2.indexOf("PHONE ");
                    int parseInt = indexOf >= 0 ? Integer.parseInt(str2.substring(indexOf + 6).trim().split("\\s+")[0]) : 0;
                    jSONObject.put("port", parseInt);
                    if (parseInt <= 0) {
                        z = false;
                    }
                    jSONObject.put("phone_on", z);
                    MainActivity.this.reply(str, jSONObject);
                    datagramSocket.close();
                    if (createMulticastLock == null || !createMulticastLock.isHeld()) {
                        return;
                    }
                } catch (Exception e) {
                    MainActivity.this.reply(str, MainActivity.err("No Local-Brain answered on this Wi-Fi. Is the phone on the home Wi-Fi, and is the phone door on (hub: Neurons > Set up phone access)?"));
                    if (createMulticastLock == null || !createMulticastLock.isHeld()) {
                        return;
                    }
                }
                createMulticastLock.release();
            } catch (Throwable th3) {
                if (createMulticastLock != null && createMulticastLock.isHeld()) {
                    createMulticastLock.release();
                }
                throw th3;
            }
        }

        @JavascriptInterface
        public void pair(final String str, final int i, final String str2, final String str3, final String str4) {
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda0
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m27lambda$pair$1$comexampleuserlocalbrainMainActivity$Bridge(str2, str3, str, i, str4, false);
                }
            }).start();
        }

        // Dec 6 (2.7.8): pair as a status panel (kiosk): no screen lock needed; the hub makes it view-only
        @JavascriptInterface
        public void pairPanel(final String str, final int i, final String str2, final String str3, final String str4) {
            new Thread(new Runnable() {
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m27lambda$pair$1$comexampleuserlocalbrainMainActivity$Bridge(str2, str3, str, i, str4, true);
                }
            }).start();
        }

        // Dec 6 (2.7.8): the hub's remote control for a status panel. screen(false) dims to black and lets the screen sleep
        // (a real power-off needs device-owner rights the app does not have); screen(true) keeps it on at normal brightness.
        @JavascriptInterface
        public void screen(final boolean on) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override // java.lang.Runnable
                public final void run() {
                    android.view.WindowManager.LayoutParams lp = MainActivity.this.getWindow().getAttributes();
                    lp.screenBrightness = on ? 1.0f : 0.0f;   // 2.7.28: a panel runs at full backlight (the board's own setting had drifted dim)
                    MainActivity.this.getWindow().setAttributes(lp);
                    if (on) {
                        MainActivity.this.getWindow().addFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    } else {
                        MainActivity.this.getWindow().clearFlags(android.view.WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
                    }
                }
            });
        }

        // 2.7.26: Local-Brain's own voice: the hub sends a ready-made clip (wav, base64); played on the ALARM stream (the media streams
        // are muted on a panel) after the alert tone. Clips queue up, so two warnings never talk over each other.
        @JavascriptInterface
        public boolean playClip(final String b64, final boolean tone) {
            final byte[] wav;
            try { wav = Lb2.unb64(b64); } catch (Exception e) { return false; }
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    MainActivity.this.clips.add(new Object[]{wav, tone});
                    if (!MainActivity.this.clipBusy) MainActivity.this.nextClip();
                }
            });
            return true;
        }

        // 2.7.25: silent updates. {owner: true} once the Dell made this board device owner (Kiosk-Silent-Updates.bat).
        @JavascriptInterface
        public String ownerState() {
            try {
                android.app.admin.DevicePolicyManager dpm = (android.app.admin.DevicePolicyManager) MainActivity.this.getSystemService(Context.DEVICE_POLICY_SERVICE);
                return "{\"owner\":" + dpm.isDeviceOwnerApp(MainActivity.this.getPackageName()) + "}";
            } catch (Exception e) { return "{\"owner\":false}"; }
        }

        // 2.7.25: the way back: this app stops being device owner (updates ask for Install again)
        @JavascriptInterface
        public boolean leaveOwner() {
            try {
                android.app.admin.DevicePolicyManager dpm = (android.app.admin.DevicePolicyManager) MainActivity.this.getSystemService(Context.DEVICE_POLICY_SERVICE);
                if (!dpm.isDeviceOwnerApp(MainActivity.this.getPackageName())) return false;
                dpm.clearDeviceOwnerApp(MainActivity.this.getPackageName());
                return true;
            } catch (Exception e) { return false; }
        }

        // 2.7.10: a status panel runs full-screen (system bars hidden; a swipe from the edge shows them for a moment)
        @JavascriptInterface
        public void fullscreen() {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.this.getWindow().getDecorView().setSystemUiVisibility(android.view.View.SYSTEM_UI_FLAG_IMMERSIVE_STICKY | android.view.View.SYSTEM_UI_FLAG_FULLSCREEN
                        | android.view.View.SYSTEM_UI_FLAG_HIDE_NAVIGATION | android.view.View.SYSTEM_UI_FLAG_LAYOUT_STABLE | android.view.View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION | android.view.View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN);
                    // 2.7.13: a status panel is silent: no tap clicks, and the board's media, system and notification sounds muted
                    MainActivity.this.web.setSoundEffectsEnabled(false);
                    MainActivity.this.getWindow().getDecorView().setSoundEffectsEnabled(false);
                    try {
                        android.media.AudioManager am = (android.media.AudioManager) MainActivity.this.getSystemService(Context.AUDIO_SERVICE);
                        for (int st : new int[]{android.media.AudioManager.STREAM_MUSIC, android.media.AudioManager.STREAM_SYSTEM, android.media.AudioManager.STREAM_NOTIFICATION}) {
                            try { am.setStreamVolume(st, 0, 0); } catch (Exception e) { }
                        }
                    } catch (Exception e) { }
                }
            });
        }

        // 2.7.10: the one-board kiosk build carries assets/kiosk.json (hub address + one-time status-panel code); others have none
        @JavascriptInterface
        public String kioskConfig() {
            try (InputStream in = MainActivity.this.getAssets().open("kiosk.json")) {
                ByteArrayOutputStream out = new ByteArrayOutputStream();
                byte[] buf = new byte[4096];
                int n;
                while ((n = in.read(buf)) > 0) {
                    out.write(buf, 0, n);
                }
                return new String(out.toByteArray(), StandardCharsets.UTF_8);
            } catch (Exception e) {
                return "";
            }
        }

        // 2.7.19: spoken warnings for the status panel ("Warning: over-temperature on the MSI GE76"). Uses the ALARM volume,
        // so the muted media / system sounds stay off. A short alert tone first; if the board has no voice, the tone alone.
        @JavascriptInterface
        public String say(final String text, final boolean tone) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    try {
                        if (tone) {
                            final android.media.ToneGenerator tg = new android.media.ToneGenerator(android.media.AudioManager.STREAM_ALARM, 90);
                            tg.startTone(android.media.ToneGenerator.TONE_CDMA_ALERT_CALL_GUARD, 700);
                            MainActivity.this.web.postDelayed(new Runnable() { @Override public void run() { tg.release(); } }, 1200);
                        }
                    } catch (Exception e) { }
                    if (text == null || text.isEmpty()) return;
                    final Runnable speak = new Runnable() {
                        @Override
                        public void run() {
                            try {
                                Bundle p = new Bundle();
                                p.putInt(android.speech.tts.TextToSpeech.Engine.KEY_PARAM_STREAM, android.media.AudioManager.STREAM_ALARM);
                                MainActivity.this.tts.speak(text, android.speech.tts.TextToSpeech.QUEUE_ADD, p, "lb" + System.currentTimeMillis());
                            } catch (Exception e) { }
                        }
                    };
                    if (MainActivity.this.ttsState == 2) { MainActivity.this.web.postDelayed(speak, tone ? 900 : 0); return; }
                    if (MainActivity.this.ttsState == 0) {
                        MainActivity.this.ttsState = 1;
                        try {
                            MainActivity.this.tts = new android.speech.tts.TextToSpeech(MainActivity.this, new android.speech.tts.TextToSpeech.OnInitListener() {
                                @Override
                                public void onInit(int st) {
                                    MainActivity.this.ttsState = st == android.speech.tts.TextToSpeech.SUCCESS ? 2 : -1;
                                    if (MainActivity.this.ttsState == 2) {
                                        try { MainActivity.this.tts.setLanguage(java.util.Locale.US); } catch (Exception e) { }
                                        MainActivity.this.web.postDelayed(speak, 300);
                                    }
                                }
                            });
                        } catch (Exception e) { MainActivity.this.ttsState = -1; }
                    }
                }
            });
            return "{\"voice\":" + (MainActivity.this.ttsState == -1 ? "false" : MainActivity.this.ttsState == 2 ? "true" : "null") + "}";
        }

        // 2.7.17: Google calendar + Gmail tiles on the status panel. Both read only what is already on the board
        // (its synced calendar; Gmail's own notifications), need a yes on the board, and send nothing to the hub.
        @JavascriptInterface
        public String calendar() {
            JSONObject o = new JSONObject();
            try {
                if (MainActivity.this.checkSelfPermission("android.permission.READ_CALENDAR") != PackageManager.PERMISSION_GRANTED) { o.put("access", false); return o.toString(); }
                o.put("access", true);
                long now = System.currentTimeMillis();
                Uri.Builder b = android.provider.CalendarContract.Instances.CONTENT_URI.buildUpon();
                android.content.ContentUris.appendId(b, now - 86400000L);
                android.content.ContentUris.appendId(b, now + 8L * 86400000L);
                String[] cols = {"title", "begin", "end", "allDay", "eventLocation", "calendar_displayName", "calendar_color"};
                JSONArray ev = new JSONArray();
                android.database.Cursor c = MainActivity.this.getContentResolver().query(b.build(), cols, null, null, "begin ASC");
                if (c != null) {
                    try {
                        while (c.moveToNext() && ev.length() < 40) {
                            if (c.getLong(2) < now && c.getInt(3) == 0) continue;
                            JSONObject e = new JSONObject();
                            e.put("title", c.getString(0) == null ? "(no title)" : c.getString(0)); e.put("begin", c.getLong(1)); e.put("end", c.getLong(2));
                            e.put("all_day", c.getInt(3) != 0); e.put("where", c.getString(4) == null ? "" : c.getString(4)); e.put("cal", c.getString(5) == null ? "" : c.getString(5));
                            e.put("color", String.format("#%06X", 0xFFFFFF & c.getInt(6)));
                            ev.put(e);
                        }
                    } finally { c.close(); }
                }
                o.put("events", ev);
            } catch (Exception e) { try { o.put("error", e.getClass().getSimpleName()); } catch (Exception e2) { } }
            return o.toString();
        }

        @JavascriptInterface
        public void askCalendar() {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() { MainActivity.this.requestPermissions(new String[]{"android.permission.READ_CALENDAR"}, 9); }
            });
        }

        @JavascriptInterface
        public String mail() {
            JSONObject o = new JSONObject();
            try {
                String en = android.provider.Settings.Secure.getString(MainActivity.this.getContentResolver(), "enabled_notification_listeners");
                o.put("access", en != null && en.contains(MainActivity.this.getPackageName()));
                boolean gm = true;
                try { MainActivity.this.getPackageManager().getPackageInfo("com.google.android.gm", 0); } catch (Exception e) { gm = false; }
                o.put("gmail", gm);
                o.put("list", new JSONArray(MainActivity.this.getSharedPreferences("mail", MODE_PRIVATE).getString("list", "[]")));
            } catch (Exception e) { }
            return o.toString();
        }

        @JavascriptInterface
        public void openMailAccess() {
            try { MainActivity.this.startActivity(new Intent("android.settings.ACTION_NOTIFICATION_LISTENER_SETTINGS")); } catch (Exception e) { }
        }

        @JavascriptInterface
        public void openAccounts() {
            try { MainActivity.this.startActivity(new Intent(android.provider.Settings.ACTION_SYNC_SETTINGS)); } catch (Exception e) { }
        }

        // 2.7.12: the kiosk's weather strip. Fixed hosts only (Open-Meteo, free, no key): the page cannot fetch any other address through this.
        @JavascriptInterface
        public void weather(final double lat, final double lon, final String id) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    String u = String.format(java.util.Locale.US, "https://api.open-meteo.com/v1/forecast?latitude=%.4f&longitude=%.4f"
                        + "&current=temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m,is_day,precipitation"
                        + "&minutely_15=precipitation,weather_code&forecast_minutely_15=12"
                        + "&hourly=precipitation_probability,precipitation,weather_code,temperature_2m,wind_gusts_10m&forecast_hours=18"
                        + "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,wind_speed_10m_max,sunrise,sunset"
                        + "&temperature_unit=fahrenheit&wind_speed_unit=mph&timezone=auto&forecast_days=7", lat, lon);
                    MainActivity.this.reply(id, wxGet(u));
                }
            }).start();
        }

        @JavascriptInterface
        public void geocode(final String name, final String id) {
            new Thread(new Runnable() {
                @Override
                public void run() {
                    String u;
                    try { u = "https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&format=json&name=" + java.net.URLEncoder.encode(name == null ? "" : name, "UTF-8"); }
                    catch (Exception e) { MainActivity.this.reply(id, MainActivity.err("bad place name")); return; }
                    MainActivity.this.reply(id, wxGet(u));
                }
            }).start();
        }

        private JSONObject wxGet(String u) {
            try {
                HttpURLConnection c = (HttpURLConnection) new URL(u).openConnection();
                c.setConnectTimeout(10000); c.setReadTimeout(15000);
                if (c.getResponseCode() != 200) return MainActivity.err("weather service said " + c.getResponseCode());
                InputStream in = c.getInputStream(); ByteArrayOutputStream bo = new ByteArrayOutputStream(); byte[] b = new byte[8192]; int n;
                while ((n = in.read(b)) > 0 && bo.size() < 200000) bo.write(b, 0, n);
                in.close(); c.disconnect();
                return new JSONObject(new String(bo.toByteArray(), StandardCharsets.UTF_8));
            } catch (Exception e) {
                return MainActivity.err("no weather: " + e.getClass().getSimpleName());
            }
        }

        @JavascriptInterface
        public String panelStatus() {
            JSONObject o = new JSONObject();
            try {
                Intent b = MainActivity.this.registerReceiver(null, new IntentFilter(Intent.ACTION_BATTERY_CHANGED));
                if (b != null) {
                    int level = b.getIntExtra("level", -1), scale = b.getIntExtra("scale", 100);
                    if (level >= 0 && scale > 0) {
                        o.put("battery", (level * 100) / scale);
                    }
                    o.put("charging", b.getIntExtra("plugged", 0) != 0);
                }
                o.put("up_s", android.os.SystemClock.elapsedRealtime() / 1000);
                // 2.7.11: what the panel is, so the hub can see it (model, Android, cores, memory, chip type)
                o.put("model", (Build.MANUFACTURER + " " + Build.MODEL + " (" + Build.HARDWARE + ")").trim());
                o.put("android", Build.VERSION.RELEASE + " / API " + Build.VERSION.SDK_INT);
                o.put("cores", Runtime.getRuntime().availableProcessors());
                o.put("abi", Build.SUPPORTED_ABIS.length > 0 ? Build.SUPPORTED_ABIS[0] : "");
                android.app.ActivityManager am = (android.app.ActivityManager) MainActivity.this.getSystemService("activity");
                if (am != null) {
                    android.app.ActivityManager.MemoryInfo mi = new android.app.ActivityManager.MemoryInfo();
                    am.getMemoryInfo(mi);
                    o.put("ram_mb", mi.totalMem / 1048576L);
                }
            } catch (Exception e) {
            }
            return o.toString();
        }

        /* renamed from: lambda$pair$1$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m27lambda$pair$1$comexampleuserlocalbrainMainActivity$Bridge(String str, String str2, String str3, int i, String str4, boolean kiosk) {
            try {
                if (!kiosk && !MainActivity.this.deviceSecure()) {
                    throw new Exception("set a screen lock (PIN, pattern or password) first");
                }
                String normCode = Lb2.normCode(str);
                String trim = str2 == null ? "My phone" : str2.trim();
                try {
                    String makeKey = MainActivity.this.makeKey(kiosk);
                    JSONObject jSONObject = new JSONObject();
                    // audit A50 (Nov 23): the code is never sent - only the MAC made with it; the hub finds the code by the MAC
                    jSONObject.put("name", trim);
                    jSONObject.put("pub", makeKey);
                    jSONObject.put("lock", !kiosk);
                    jSONObject.put("mac", Lb2.hmacHex(normCode, "lb2-pair|" + trim + "|" + makeKey));
                    JSONObject jSONObject2 = new JSONObject(MainActivity.http("http://" + str3 + ":" + i + "/pair2", jSONObject.toString(), 20000, 5000));
                    String string = jSONObject2.getString("device");
                    String string2 = jSONObject2.getString("hub_n");
                    int i2 = jSONObject2.getInt("hub_e");
                    if (!Lb2.sameText(jSONObject2.optString("mac"), Lb2.hmacHex(normCode, "lb2-hub|" + string + "|" + string2 + "|" + i2))) {
                        throw new Exception("the answer did not prove it knows the code: this may not be your hub");
                    }
                    String hubCode = Lb2.hubCode(Lb2.unb64(string2));
                    JSONArray home = jSONObject2.optJSONArray("home");
                    if (home == null) {
                        home = new JSONArray();
                    }
                    boolean seen = false;
                    for (int i3 = 0; i3 < home.length(); i3++) {
                        if (str3.equals(home.optString(i3))) {
                            seen = true;
                        }
                    }
                    if (!seen) {
                        home.put(str3);
                    }
                    MainActivity.this.prefs.edit().putString("device", string).putString("hub_n", string2).putInt("hub_e", i2).putString("hub", jSONObject2.optString("hub")).putString("hub_code", hubCode).putString("home", home.toString()).putString("away", jSONObject2.optString("away", "")).putInt("port", jSONObject2.optInt("port", i)).putBoolean("kiosk", kiosk).putBoolean("view_only", jSONObject2.optBoolean("view_only", false)).apply();
                    MainActivity.this.session = null;
                    JSONObject ok = new JSONObject();
                    ok.put("ok", true);
                    ok.put("hub", jSONObject2.optString("hub"));
                    ok.put("hub_code", hubCode);
                    MainActivity.this.reply(str4, ok);
                } catch (Exception e) {
                    MainActivity.this.reply(str4, MainActivity.err("Pairing did not work: " + e.getMessage()));
                }
            } catch (Exception e2) {
                MainActivity.this.reply(str4, MainActivity.err("Pairing did not work: " + e2.getMessage()));
            }
        }

        @JavascriptInterface
        public void request(final String str, final String str2, final String str3, final String str4) {
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda1
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m30x6d2f820b(str4, str, str2, str3);
                }
            }).start();
        }

        /* renamed from: lambda$request$2$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m30x6d2f820b(String str, String str2, String str3, String str4) {
            try {
                MainActivity.this.reply(str, MainActivity.this.request(str2, str3, "1".equals(str4)));
            } catch (Exception e) {
                MainActivity.this.reply(str, MainActivity.err(e.getMessage() == null ? e.toString() : e.getMessage()));
            }
        }

        @JavascriptInterface
        public void update() {
            final MainActivity mainActivity = MainActivity.this;
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda7
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.this.doUpdate();
                }
            }).start();
        }

        @JavascriptInterface
        public void checkUpdate(final String str) {
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda4
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m25x1c44586f(str);
                }
            }).start();
        }

        /* renamed from: lambda$checkUpdate$4$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m25x1c44586f(String str) {
            try {
                JSONObject request = MainActivity.this.request("app", "{\"code\":" + MainActivity.this.myCode() + ",\"name\":" + Lb2.q(MainActivity.this.myName()) + "}", false);
                JSONObject jSONObject = new JSONObject();
                jSONObject.put("mine", MainActivity.this.myName());
                jSONObject.put("hub", request.optString("name"));
                jSONObject.put("newer", request.optLong("code", 0L) > MainActivity.this.myCode());
                jSONObject.put("notes", request.optString("notes"));
                jSONObject.put("allowed", MainActivity.this.getPackageManager().canRequestPackageInstalls());
                MainActivity.this.reply(str, jSONObject);
            } catch (Exception e) {
                MainActivity.this.reply(str, MainActivity.err(e.getMessage() == null ? e.toString() : e.getMessage()));
            }
        }

        @JavascriptInterface
        public boolean canInstall() {
            return MainActivity.this.getPackageManager().canRequestPackageInstalls();
        }

        @JavascriptInterface
        public void openInstallSettings() {
            MainActivity.this.startActivity(new Intent("android.settings.MANAGE_UNKNOWN_APP_SOURCES", Uri.parse("package:" + MainActivity.this.getPackageName())));
        }

        @JavascriptInterface
        public String pmState() {
            try {
                return MainActivity.this.pm.state().toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void pmDownload(String str, boolean z) {
            MainActivity.this.pm.download(str, z || MainActivity.this.onWifi());
        }

        @JavascriptInterface
        public void pmStopDownload() {
            MainActivity.this.pm.stopDownload();
        }

        @JavascriptInterface
        public boolean pmDelete(String str) {
            return MainActivity.this.pm.delete(str);
        }

        @JavascriptInterface
        public void pmChat(final String str, final String str2, final int i, final String str3) {
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda6
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m28x8d54ef0e(str, str3, str2, i);
                }
            }).start();
        }

        /* renamed from: lambda$pmChat$5$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m28x8d54ef0e(String str, String str2, String str3, int i) {
            try {
                // audit A61: while the phone is lent, phone chat uses the model that is already loaded for the cluster instead
                // of swapping it (each side used to restart the other mid-answer). The answer says which model replied.
                if (!(LendService.active && PhoneModel.alive() && PhoneModel.onLan())) {
                    MainActivity.this.pm.start(str);
                }
                MainActivity.this.reply(str2, MainActivity.this.pm.chat(str3, i));
            } catch (Exception e) {
                MainActivity.this.reply(str2, MainActivity.err(e.getMessage() == null ? e.toString() : e.getMessage()));
            }
        }

        @JavascriptInterface
        public void pmStop() {
            // audit A61 (Nov 26): while the phone is lent, "Use" / stop in the Phone AI card no longer kills the cluster's model
            if (LendService.active && PhoneModel.onLan()) {
                return;
            }
            PhoneModel.stop();
        }

        @JavascriptInterface
        public String lendState() {
            try {
                JSONObject jSONObject = new JSONObject();
                jSONObject.put("on", MainActivity.this.prefs.getBoolean("lend", false));
                jSONObject.put("active", LendService.active);
                jSONObject.put("status", LendService.status);
                jSONObject.put("accepted", LendService.accepted);
                jSONObject.put("model", MainActivity.this.prefs.getString("lend_model", ""));
                return jSONObject.toString();
            } catch (Exception e) {
                return "{}";
            }
        }

        @JavascriptInterface
        public void setLend(boolean z, String str) {
            SharedPreferences.Editor putBoolean = MainActivity.this.prefs.edit().putBoolean("lend", z);
            if (str == null) {
                str = "";
            }
            putBoolean.putString("lend_model", str).apply();
            if (z) {
                if (Build.VERSION.SDK_INT >= 33 && MainActivity.this.checkSelfPermission("android.permission.POST_NOTIFICATIONS") != 0) {
                    MainActivity.this.runOnUiThread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda3
                        @Override // java.lang.Runnable
                        public final void run() {
                            MainActivity.Bridge.this.m31x74e609f1();
                        }
                    });
                }
                LendService.start(MainActivity.this);
                return;
            }
            LendService.stop(MainActivity.this);
        }

        /* renamed from: lambda$setLend$6$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m31x74e609f1() {
            MainActivity.this.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 7);
        }

        @JavascriptInterface
        public void webSearch(final String str, final String str2) {
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda5
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m32xdba3191d(str, str2);
                }
            }).start();
        }

        /* renamed from: lambda$webSearch$7$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m32xdba3191d(String str, String str2) {
            try {
                JSONObject jSONObject = new JSONObject();
                jSONObject.put("results", PhoneModel.search(str));
                MainActivity.this.reply(str2, jSONObject);
            } catch (Exception e) {
                MainActivity.this.reply(str2, MainActivity.err("search failed: " + e.getMessage()));
            }
        }

        @JavascriptInterface
        public void readPage(final String str, final String str2) {
            new Thread(new Runnable() { // from class: com.exampleuser.localbrain.MainActivity$Bridge$$ExternalSyntheticLambda2
                @Override // java.lang.Runnable
                public final void run() {
                    MainActivity.Bridge.this.m29xa9009b61(str, str2);
                }
            }).start();
        }

        /* renamed from: lambda$readPage$8$com-exampleuser-localbrain-MainActivity$Bridge, reason: not valid java name */
        /* synthetic */ void m29xa9009b61(String str, String str2) {
            try {
                JSONObject jSONObject = new JSONObject();
                jSONObject.put("text", PhoneModel.page(str));
                MainActivity.this.reply(str2, jSONObject);
            } catch (Exception e) {
                MainActivity.this.reply(str2, MainActivity.err("could not read the page: " + e.getMessage()));
            }
        }

        @JavascriptInterface
        public void lockNow() {
            MainActivity.this.session = null;
        }

        // 2.7.5: Watch the hub (WatchJob)
        @JavascriptInterface
        public String watchState() {
            return WatchJob.state(MainActivity.this);
        }

        @JavascriptInterface
        public void watchSet(boolean on) {
            if (on && Build.VERSION.SDK_INT >= 33 && MainActivity.this.checkSelfPermission("android.permission.POST_NOTIFICATIONS") != 0) {
                MainActivity.this.runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        MainActivity.this.requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 8);
                    }
                });
            }
            WatchJob.set(MainActivity.this, on);
        }

        @JavascriptInterface
        public void watchAck(String json) {
            WatchJob.ack(MainActivity.this, json == null ? "{}" : json);
        }

        // 2.7.20: Shifts tab: "camera" or "pick"; answers {data: base64 JPEG, w, h} | {cancel: true} | {error}
        @JavascriptInterface
        public void photo(final String src, final String cb) {
            MainActivity.this.runOnUiThread(new Runnable() { @Override public void run() { MainActivity.this.photoStart(src, cb); } });
        }

        // 2.7.20: set the phone's own alarm clock (the phone's clock app shows it; nothing is set without this tap)
        @JavascriptInterface
        public String phoneAlarm(int h, int m, String label) {
            try {
                Intent it = new Intent(android.provider.AlarmClock.ACTION_SET_ALARM);
                it.putExtra(android.provider.AlarmClock.EXTRA_HOUR, h); it.putExtra(android.provider.AlarmClock.EXTRA_MINUTES, m);
                it.putExtra(android.provider.AlarmClock.EXTRA_MESSAGE, label == null ? "Work" : label);
                it.putExtra(android.provider.AlarmClock.EXTRA_SKIP_UI, false);
                MainActivity.this.startActivity(it);
                return "";
            } catch (Exception e) { return "no clock app answered"; }
        }

        // 2.7.20: the wake alarm: the board's alarm sound, looping on the alarm stream until alarm(false)
        @JavascriptInterface
        public void alarm(final boolean on) {
            MainActivity.this.runOnUiThread(new Runnable() { @Override public void run() { MainActivity.this.alarmRing(on); } });
        }

        // 2.7.20: night mode during a sleep window: the screen's own brightness, 0.02..1 (or -1 = the board's normal setting)
        @JavascriptInterface
        public void brightness(final float v) {
            MainActivity.this.runOnUiThread(new Runnable() {
                @Override
                public void run() {
                    android.view.WindowManager.LayoutParams lp = MainActivity.this.getWindow().getAttributes();
                    lp.screenBrightness = v < 0 ? android.view.WindowManager.LayoutParams.BRIGHTNESS_OVERRIDE_NONE : Math.max(0.02f, Math.min(1f, v));
                    MainActivity.this.getWindow().setAttributes(lp);
                }
            });
        }
    }
}
