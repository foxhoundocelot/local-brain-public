package com.exampleuser.localbrain;

import android.app.ActivityManager;
import android.content.Context;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.io.OutputStream;
import java.io.RandomAccessFile;
import java.net.HttpURLConnection;
import java.net.URL;
import java.net.URLDecoder;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.util.Base64;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.json.JSONArray;
import org.json.JSONObject;

/* loaded from: classes.dex */
public final class PhoneModel {
    static final int PORT = 18181;
    static final String UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36";
    private static volatile Process proc;
    // audit A56 (Nov 26): PLOCK is held only for a moment (start the process / kill it); the up-to-2-minute wait for the model
    // to load happens outside it, so stop() on the UI thread never waits for a load. START keeps two loads from overlapping.
    private static final Object PLOCK = new Object();
    private static final Object START = new Object();
    private static volatile int gen = 0;
    // audit A63 (Nov 26): one download per file at a time
    private static final java.util.Set<String> DOWNLOADING = java.util.Collections.synchronizedSet(new java.util.HashSet<String>());
    // audit A61 (Nov 26): answers in progress on the phone model (chat); the lend loop does not swap the model while > 0
    private static final java.util.concurrent.atomic.AtomicInteger BUSY = new java.util.concurrent.atomic.AtomicInteger();
    private final Context ctx;
    private final Say say;
    private volatile boolean stopDownload;
    static final String[][] PICKS = {new String[]{"qwen3-4b", "Qwen3 4B Instruct (best for 8 GB phones)", "https://huggingface.co/unsloth/Qwen3-4B-Instruct-2507-GGUF/resolve/main/Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "2500000000", "7"}, new String[]{"qwen3-1.7b", "Qwen3 1.7B (faster; for 6 GB phones)", "https://huggingface.co/unsloth/Qwen3-1.7B-GGUF/resolve/main/Qwen3-1.7B-Q4_K_M.gguf", "1110000000", "4"}};
    private static volatile String running = "";
    private static volatile String host = "127.0.0.1";
    static volatile boolean lan = false;

    public interface Say {
        void say(String str, JSONObject jSONObject);
    }

    PhoneModel(Context context, Say say) {
        this.ctx = context;
        this.say = say;
    }

    // Nov 24 (2.7.3): 8-core phones (Snapdragon 865 etc.: 1+3 big + 4 little cores) are faster on the 4 big cores - the little ones
    // make the big ones wait. Others: as before.
    static int threads() {
        int n = Runtime.getRuntime().availableProcessors();
        return n >= 8 ? 4 : Math.max(2, Math.min(6, n - 2));
    }

    File dir() {
        File file = new File(this.ctx.getFilesDir(), "models");
        file.mkdirs();
        return file;
    }

    long ramGb() {
        ActivityManager.MemoryInfo mi = new ActivityManager.MemoryInfo();
        ((ActivityManager) this.ctx.getSystemService("activity")).getMemoryInfo(mi);
        return Math.round(mi.totalMem / 1.0E9d);
    }

    JSONObject state() throws Exception {
        JSONObject jSONObject = new JSONObject();
        long ramGb = ramGb();
        jSONObject.put("ram_gb", ramGb);
        jSONObject.put("free_gb", Math.round(dir().getUsableSpace() / 1.0E8d) / 10.0d);
        JSONArray jSONArray = new JSONArray();
        String[][] strArr = PICKS;
        int length = strArr.length;
        int i = 0;
        while (i < length) {
            String[] strArr2 = strArr[i];
            JSONObject jSONObject2 = new JSONObject();
            jSONObject2.put("id", strArr2[0]);
            jSONObject2.put("name", strArr2[1]);
            jSONObject2.put("url", strArr2[2]);
            int i2 = length;
            jSONObject2.put("gb", Math.round(Long.parseLong(strArr2[3]) / 1.0E8d) / 10.0d);
            jSONObject2.put("fits", ramGb >= Long.parseLong(strArr2[4]));
            jSONArray.put(jSONObject2);
            i++;
            length = i2;
        }
        jSONObject.put("picks", jSONArray);
        jSONObject.put("suggest", ramGb >= 7 ? "qwen3-4b" : "qwen3-1.7b");
        JSONArray jSONArray2 = new JSONArray();
        File[] listFiles = dir().listFiles();
        if (listFiles != null) {
            for (File file : listFiles) {
                if (file.getName().endsWith(".gguf")) {
                    JSONObject jSONObject3 = new JSONObject();
                    jSONObject3.put("file", file.getName());
                    jSONObject3.put("gb", Math.round(file.length() / 1.0E8d) / 10.0d);
                    jSONArray2.put(jSONObject3);
                }
            }
        }
        jSONObject.put("have", jSONArray2);
        jSONObject.put("running", running);
        return jSONObject;
    }

    void download(final String str, final boolean z) {
        this.stopDownload = false;
        new Thread(new Runnable() { // from class: com.exampleuser.localbrain.PhoneModel$$ExternalSyntheticLambda0
            @Override // java.lang.Runnable
            public final void run() {
                PhoneModel.this.m33lambda$download$0$comexampleuserlocalbrainPhoneModel(str, z);
            }
        }).start();
    }

    /* Model download (rewritten by hand when the source was rebuilt from 2.6.0, Nov 16 2026). Resumes a .part file. */
    void m33lambda$download$0$comexampleuserlocalbrainPhoneModel(String str, boolean z) {
        try {
            if (!str.startsWith("https://huggingface.co/") || !str.toLowerCase().contains(".gguf")) {
                throw new Exception("give a https://huggingface.co/... link to a .gguf file");
            }
            if (!z) {
                throw new Exception("not on Wi-Fi: turn on \"use mobile data\" to download anyway");
            }
            String name = str.substring(str.lastIndexOf('/') + 1).split("\\?")[0];
            if (name.isEmpty() || name.contains("..") || name.contains("\\")) {
                throw new Exception("odd file name in the link");
            }
            if (!DOWNLOADING.add(name)) {
                throw new Exception(name + " is already downloading");
            }
            try {
                downloadFile(str, name);
            } finally {
                DOWNLOADING.remove(name);
            }
        } catch (Exception e) {
            JSONObject j3 = new JSONObject();
            try {
                j3.put("error", e.getMessage());
            } catch (Exception e2) {
            }
            this.say.say("download_error", j3);
        }
    }

    /* audit A63 (Nov 26): Hugging Face sends the file's SHA-256 (X-Linked-Etag) on the resolve link; "" when it does not */
    static String hfSha256(String url) {
        try {
            HttpURLConnection h = (HttpURLConnection) new URL(url).openConnection();
            h.setInstanceFollowRedirects(false);
            h.setRequestMethod("HEAD");
            h.setConnectTimeout(15000);
            h.setReadTimeout(15000);
            h.setRequestProperty("User-Agent", "Local-Brain-Android");
            h.getResponseCode();
            String e = h.getHeaderField("X-Linked-Etag");
            h.disconnect();
            return shaOrEmpty(e);
        } catch (Exception e) {
            return "";
        }
    }

    static String shaOrEmpty(String etag) {
        if (etag == null) {
            return "";
        }
        String e = etag.trim();
        if (e.startsWith("W/")) {
            e = e.substring(2);
        }
        e = e.replace("\"", "").toLowerCase();
        return e.matches("[0-9a-f]{64}") ? e : "";
    }

    static String sha256File(File f) throws Exception {
        java.security.MessageDigest md = java.security.MessageDigest.getInstance("SHA-256");
        try (InputStream in = new java.io.FileInputStream(f)) {
            byte[] buf = new byte[1 << 20];
            int n;
            while ((n = in.read(buf)) > 0) {
                md.update(buf, 0, n);
            }
        }
        StringBuilder sb = new StringBuilder();
        for (byte b : md.digest()) {
            sb.append(String.format("%02x", b & 255));
        }
        return sb.toString();
    }

    private void downloadFile(String str, String name) throws Exception {
        {
            File part = new File(dir(), name + ".part");
            File done = new File(dir(), name);
            String want = hfSha256(str);
            long have = part.exists() ? part.length() : 0L;
            HttpURLConnection c = (HttpURLConnection) new URL(str).openConnection();
            c.setInstanceFollowRedirects(true);
            c.setConnectTimeout(15000);
            c.setReadTimeout(60000);
            c.setRequestProperty("User-Agent", "Local-Brain-Android");
            if (have > 0) {
                c.setRequestProperty("Range", "bytes=" + have + "-");
            }
            int code = c.getResponseCode();
            boolean whole = false;
            if (code == 200) {
                have = 0;
            } else if (code == 416 && have > 0) {
                whole = true;   // audit A63: the .part is already complete (a kill after the last byte) - check it below
                String cr = c.getHeaderField("Content-Range");   // bytes */<size>
                if (cr != null && cr.matches("bytes \\*/\\d+") && Long.parseLong(cr.substring(cr.indexOf('/') + 1)) != have) {
                    part.delete();
                    throw new Exception("the half-downloaded file did not fit: it was deleted, press Download again");
                }
            } else if (code != 206) {
                throw new Exception("Hugging Face answered " + code);
            }
            long total = whole ? have : Math.max(0L, c.getContentLengthLong()) + have;
            if (!whole) {
            if (total > dir().getUsableSpace() + have) {
                throw new Exception("not enough free space on the phone");
            }
            try (InputStream in = c.getInputStream(); RandomAccessFile out = new RandomAccessFile(part, "rw")) {
                out.setLength(have);
                out.seek(have);
                byte[] buf = new byte[65536];
                long last = 0;
                int n;
                while ((n = in.read(buf)) > 0) {
                    if (this.stopDownload) {
                        throw new Exception("stopped");
                    }
                    out.write(buf, 0, n);
                    have += n;
                    if (System.currentTimeMillis() - last > 700) {
                        last = System.currentTimeMillis();
                        JSONObject j = new JSONObject();
                        j.put("file", name);
                        j.put("done", have);
                        j.put("total", total);
                        this.say.say("download", j);
                    }
                }
            }
            }
            c.disconnect();
            if (total > 0 && have < total) {
                throw new Exception("the download stopped early: press Download again to continue");
            }
            if (!want.isEmpty()) {
                JSONObject jc = new JSONObject();
                jc.put("file", name);
                jc.put("done", have);
                jc.put("total", total);
                jc.put("checking", true);
                this.say.say("download", jc);
                if (!want.equals(sha256File(part))) {
                    part.delete();
                    throw new Exception("the downloaded file is damaged (checksum does not match Hugging Face): it was deleted, press Download again");
                }
            }
            if (!part.renameTo(done)) {
                throw new Exception("could not save the file");
            }
            JSONObject j2 = new JSONObject();
            j2.put("file", name);
            j2.put("checked", !want.isEmpty());
            this.say.say("downloaded", j2);
        }
    }

    void stopDownload() {
        this.stopDownload = true;
    }

    boolean delete(String str) {
        if (str == null || str.contains("/") || str.contains("..")) {
            return false;
        }
        if (str.equals(running)) {
            stop();
        }
        new File(dir(), str + ".part").delete();
        return new File(dir(), str).delete();
    }

    void start(String str) throws Exception {
        start(str, lan);
    }

    void start(String str, boolean z) throws Exception {
        synchronized (START) {
            Process mine;
            int myGen;
            synchronized (PLOCK) {
            String str2 = z ? "0.0.0.0" : "127.0.0.1";
            if (proc != null && str.equals(running) && alive() && str2.equals(host)) {
                return;
            }
            if (BUSY.get() > 0 && alive()) {
                throw new Exception("the phone model is answering: try again when it is done");   // audit A61
            }
            stopLocked();
            host = str2;
            File file = new File(dir(), str);
            if (!file.isFile()) {
                throw new Exception("that model is not on the phone");
            }
            String str3 = this.ctx.getApplicationInfo().nativeLibraryDir;
            ProcessBuilder processBuilder = new ProcessBuilder(str3 + "/libllamaserver.so", "-m", file.getAbsolutePath(), "--host", host, "--port", String.valueOf(PORT), "-c", "4096", "-t", String.valueOf(threads()), "--jinja", "--no-webui", "--reasoning-budget", "0");
            processBuilder.environment().put("LD_LIBRARY_PATH", str3);
            processBuilder.directory(this.ctx.getFilesDir());
            processBuilder.redirectErrorStream(true);
            processBuilder.redirectOutput(new File(this.ctx.getFilesDir(), "engine.log"));
            proc = processBuilder.start();
            running = str;
            mine = proc;
            myGen = ++gen;
            }
            long currentTimeMillis = System.currentTimeMillis();
            while (System.currentTimeMillis() - currentTimeMillis < 120000) {
                if (gen != myGen) {
                    throw new Exception("the model was stopped while loading");
                }
                if (!isAlive(mine)) {
                    throw new Exception("the engine stopped while loading: " + logTail());
                }
                try {
                    HttpURLConnection hc = (HttpURLConnection) new URL("http://127.0.0.1:18181/health").openConnection();
                    hc.setConnectTimeout(1000);
                    hc.setReadTimeout(2000);
                    if (hc.getResponseCode() == 200) {
                        return;
                    }
                } catch (Exception e) {
                }
                Thread.sleep(500L);
            }
            throw new Exception("the model took too long to load");
        }
    }

    static String running() {
        return running;
    }

    static boolean onLan() {
        return proc != null && "0.0.0.0".equals(host);
    }

    static boolean alive() {
        return isAlive(proc);
    }

    static boolean isAlive(Process p) {
        if (p == null) {
            return false;
        }
        try {
            p.exitValue();
            return false;
        } catch (IllegalThreadStateException e) {
            return true;
        }
    }

    static int busy() {
        return BUSY.get();
    }

    /* audit A56: never waits for a model that is loading - it kills the process and the loader notices (gen changed) */
    static void stop() {
        synchronized (PLOCK) {
            stopLocked();
        }
    }

    private static void stopLocked() {
        gen++;
        if (proc != null) {
            proc.destroy();
            proc = null;
        }
        running = "";
        host = "127.0.0.1";
    }

    String logTail() {
        try {
            String log = new String(Files.readAllBytes(new File(this.ctx.getFilesDir(), "engine.log").toPath()), StandardCharsets.UTF_8);
            return log.substring(Math.max(0, log.length() - 400)).replaceAll("\\s+", " ");
        } catch (Exception e) {
            return "(no log)";
        }
    }

    JSONObject chat(String str, int i) throws Exception {
        JSONObject jSONObject = new JSONObject();
        jSONObject.put("messages", new JSONArray(str));
        jSONObject.put("max_tokens", i);
        jSONObject.put("temperature", 0.5d);
        jSONObject.put("stream", false);
        HttpURLConnection httpURLConnection = (HttpURLConnection) new URL("http://127.0.0.1:18181/v1/chat/completions").openConnection();
        httpURLConnection.setConnectTimeout(3000);
        httpURLConnection.setReadTimeout(600000);
        httpURLConnection.setRequestMethod("POST");
        httpURLConnection.setDoOutput(true);
        httpURLConnection.setRequestProperty("Content-Type", "application/json");
        byte[] bytes = jSONObject.toString().getBytes(StandardCharsets.UTF_8);
        BUSY.incrementAndGet();   // audit A61
        try {
            return chatSend(httpURLConnection, bytes);
        } finally {
            BUSY.decrementAndGet();
        }
    }

    private JSONObject chatSend(HttpURLConnection httpURLConnection, byte[] bytes) throws Exception {
        OutputStream outputStream = httpURLConnection.getOutputStream();
        try {
            outputStream.write(bytes);
            if (outputStream != null) {
                outputStream.close();
            }
            if (httpURLConnection.getResponseCode() != 200) {
                throw new Exception("the phone model answered " + httpURLConnection.getResponseCode());
            }
            JSONObject jSONObject2 = new JSONObject(read(httpURLConnection.getInputStream()));
            JSONObject jSONObject3 = new JSONObject();
            jSONObject3.put("text", jSONObject2.getJSONArray("choices").getJSONObject(0).getJSONObject("message").optString("content", ""));
            JSONObject timings = jSONObject2.optJSONObject("timings");
            if (timings != null) {
                jSONObject3.put("tps", Math.round(timings.optDouble("predicted_per_second", 0.0d) * 10.0d) / 10.0d);
            }
            jSONObject3.put("model", running);
            return jSONObject3;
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

    static JSONArray search(String str) throws Exception {
        JSONArray jSONArray = new JSONArray();
        try {
            Matcher matcher = Pattern.compile("class=\"result__a\"[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>(.*?)(?=class=\"result__a\"|$)", 32).matcher(post("https://html.duckduckgo.com/html/", "q=" + URLEncoder.encode(str, "UTF-8")));
            while (matcher.find() && jSONArray.length() < 5) {
                String group = matcher.group(1);
                Matcher matcher2 = Pattern.compile("uddg=([^&]+)").matcher(group);
                if (matcher2.find()) {
                    group = URLDecoder.decode(matcher2.group(1), "UTF-8");
                }
                if (group.startsWith("//")) {
                    group = "https:" + group;
                }
                if (group.startsWith("http") && !group.contains("duckduckgo.com/y.js")) {
                    Matcher matcher3 = Pattern.compile("class=\"result__snippet\"[^>]*>(.*?)</a>", 32).matcher(matcher.group(3));
                    JSONObject jSONObject = new JSONObject();
                    jSONObject.put("url", group);
                    jSONObject.put("title", text(matcher.group(2)));
                    jSONObject.put("snippet", matcher3.find() ? text(matcher3.group(1)) : "");
                    jSONArray.put(jSONObject);
                }
            }
        } catch (Exception e) {
        }
        if (jSONArray.length() > 0) {
            return jSONArray;
        }
        Matcher matcher4 = Pattern.compile("<li class=\"b_algo\".*?<h2[^>]*>\\s*<a[^>]+href=\"(http[^\"]+)\"[^>]*>(.*?)</a>(.*?)</li>", 32).matcher(get("https://www.bing.com/search?setlang=en&q=" + URLEncoder.encode(str, "UTF-8"), 15000));
        for (int i = 5; matcher4.find() && jSONArray.length() < i; i = 5) {
            String replace = matcher4.group(1).replace("&amp;", "&");
            Matcher matcher5 = Pattern.compile("[?&]u=a1([^&]+)").matcher(replace);
            if (matcher5.find()) {
                try {
                    replace = new String(Base64.getUrlDecoder().decode(matcher5.group(1).replace('+', '-').replace('/', '_').replaceAll("=+$", "")), StandardCharsets.UTF_8);
                } catch (Exception e2) {
                }
            }
            Matcher matcher6 = Pattern.compile("<p[^>]*>(.*?)</p>", 32).matcher(matcher4.group(3));
            JSONObject jSONObject2 = new JSONObject();
            jSONObject2.put("url", replace);
            jSONObject2.put("title", text(matcher4.group(2)));
            jSONObject2.put("snippet", matcher6.find() ? text(matcher6.group(1)) : "");
            jSONArray.put(jSONObject2);
        }
        if (jSONArray.length() == 0) {
            throw new Exception("no results (the search sites may be asking for a check)");
        }
        return jSONArray;
    }

    static String post(String str, String str2) throws Exception {
        HttpURLConnection httpURLConnection = (HttpURLConnection) new URL(str).openConnection();
        httpURLConnection.setConnectTimeout(15000);
        httpURLConnection.setReadTimeout(15000);
        httpURLConnection.setRequestMethod("POST");
        httpURLConnection.setDoOutput(true);
        httpURLConnection.setRequestProperty("User-Agent", UA);
        httpURLConnection.setRequestProperty("Content-Type", "application/x-www-form-urlencoded");
        OutputStream outputStream = httpURLConnection.getOutputStream();
        try {
            outputStream.write(str2.getBytes(StandardCharsets.UTF_8));
            if (outputStream != null) {
                outputStream.close();
            }
            if (httpURLConnection.getResponseCode() >= 400) {
                throw new Exception("answered " + httpURLConnection.getResponseCode());
            }
            return read(httpURLConnection.getInputStream());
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

    static String page(String str) throws Exception {
        if (!str.startsWith("http")) {
            throw new Exception("bad link");
        }
        String text = text(get(str, 15000).replaceAll("(?is)<(script|style|nav|footer|header)[^>]*>.*?</\\1>", " "));
        return text.length() > 6000 ? text.substring(0, 6000) : text;
    }

    static String text(String str) {
        return str.replaceAll("(?s)<[^>]+>", " ").replace("&amp;", "&").replace("&quot;", "\"").replace("&#x27;", "'").replace("&#39;", "'").replace("&lt;", "<").replace("&gt;", ">").replace("&nbsp;", " ").replaceAll("\\s+", " ").trim();
    }

    static String get(String str, int i) throws Exception {
        HttpURLConnection httpURLConnection = (HttpURLConnection) new URL(str).openConnection();
        httpURLConnection.setConnectTimeout(i);
        httpURLConnection.setReadTimeout(i);
        httpURLConnection.setInstanceFollowRedirects(true);
        httpURLConnection.setRequestProperty("User-Agent", UA);
        if (httpURLConnection.getResponseCode() >= 400) {
            throw new Exception("the page answered " + httpURLConnection.getResponseCode());
        }
        return read(httpURLConnection.getInputStream());
    }

    static String read(InputStream inputStream) throws Exception {
        ByteArrayOutputStream byteArrayOutputStream = new ByteArrayOutputStream();
        byte[] bArr = new byte[8192];
        do {
            int read = inputStream.read(bArr);
            if (read <= 0) {
                break;
            }
            byteArrayOutputStream.write(bArr, 0, read);
        } while (byteArrayOutputStream.size() <= 3000000);
        inputStream.close();
        return byteArrayOutputStream.toString("UTF-8");
    }
}
