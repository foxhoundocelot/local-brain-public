package com.exampleuser.localbrain;

import java.math.BigInteger;
import java.nio.charset.StandardCharsets;
import java.security.AlgorithmParameters;
import java.security.KeyFactory;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.MessageDigest;
import java.security.PublicKey;
import java.security.Signature;
import java.security.interfaces.ECPublicKey;
import java.security.spec.ECGenParameterSpec;
import java.security.spec.ECParameterSpec;
import java.security.spec.ECPoint;
import java.security.spec.ECPublicKeySpec;
import java.security.spec.RSAPublicKeySpec;
import java.util.Arrays;
import java.util.Base64;
import java.util.Locale;
import javax.crypto.KeyAgreement;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

/* loaded from: classes.dex */
public final class Lb2 {
    static final Base64.Encoder B64 = Base64.getEncoder();
    static final Base64.Decoder UNB64 = Base64.getDecoder();
    private static final BigInteger P1305 = BigInteger.ONE.shiftLeft(130).subtract(BigInteger.valueOf(5));

    public static final class Hello {
        public String body;
        KeyPair eph;
        String t1;
    }

    public interface Signer {
        byte[] sign(byte[] bArr) throws Exception;
    }

    public static final class Session {
        public byte[] c2s;
        public long ctr;
        public long exp;
        public byte[] s2c;
        public String sid;

        public synchronized long next() {
            long j;
            j = this.ctr + 1;
            this.ctr = j;
            return j;
        }
    }

    public static String b64(byte[] bArr) {
        return B64.encodeToString(bArr);
    }

    public static byte[] unb64(String str) {
        return UNB64.decode(str);
    }

    static byte[] utf8(String str) {
        return str.getBytes(StandardCharsets.UTF_8);
    }

    public static String hmacHex(String str, String str2) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(utf8(str), "HmacSHA256"));
        byte[] doFinal = mac.doFinal(utf8(str2));
        StringBuilder sb = new StringBuilder();
        for (byte b : doFinal) {
            sb.append(String.format("%02x", Integer.valueOf(b & 255)));
        }
        return sb.toString();
    }

    public static boolean sameText(String str, String str2) {
        return (str == null || str2 == null || !MessageDigest.isEqual(utf8(str), utf8(str2))) ? false : true;
    }

    public static String normCode(String str) {
        return str == null ? "" : str.toUpperCase().replaceAll("[^A-Z0-9]", "");
    }

    public static String hubCode(byte[] bArr) throws Exception {
        MessageDigest messageDigest = MessageDigest.getInstance("SHA-256");
        messageDigest.update(utf8("local-brain-pair:"));
        messageDigest.update(bArr);
        int intValue = new BigInteger(1, Arrays.copyOf(messageDigest.digest(), 8)).mod(BigInteger.valueOf(1000000L)).intValue();
        return String.format("%03d %03d", Integer.valueOf(intValue / 1000), Integer.valueOf(intValue % 1000));
    }

    public static byte[] hkdf(byte[] bArr, byte[] bArr2, byte[] bArr3, int i) throws Exception {
        Mac mac = Mac.getInstance("HmacSHA256");
        mac.init(new SecretKeySpec(bArr2, "HmacSHA256"));
        byte[] doFinal = mac.doFinal(bArr);
        byte[] bArr4 = new byte[i];
        byte[] bArr5 = new byte[0];
        int i2 = 0;
        int i3 = 1;
        while (i2 < i) {
            mac.init(new SecretKeySpec(doFinal, "HmacSHA256"));
            mac.update(bArr5);
            mac.update(bArr3);
            mac.update((byte) i3);
            bArr5 = mac.doFinal();
            int min = Math.min(bArr5.length, i - i2);
            System.arraycopy(bArr5, 0, bArr4, i2, min);
            i2 += min;
            i3++;
        }
        return bArr4;
    }

    static byte[] sha256(byte[] bArr) throws Exception {
        return MessageDigest.getInstance("SHA-256").digest(bArr);
    }

    public static byte[] nonce(long j) {
        byte[] bArr = new byte[12];
        for (int i = 0; i < 8; i++) {
            bArr[11 - i] = (byte) (j >>> (i * 8));
        }
        return bArr;
    }

    static byte[] raw(ECPublicKey eCPublicKey) {
        byte[] bArr = new byte[65];
        bArr[0] = 4;
        put32(bArr, 1, eCPublicKey.getW().getAffineX());
        put32(bArr, 33, eCPublicKey.getW().getAffineY());
        return bArr;
    }

    static void put32(byte[] bArr, int i, BigInteger bigInteger) {
        byte[] byteArray = bigInteger.toByteArray();
        int length = byteArray.length > 32 ? byteArray.length - 32 : 0;
        int length2 = byteArray.length - length;
        System.arraycopy(byteArray, length, bArr, (i + 32) - length2, length2);
    }

    static PublicKey fromRaw(byte[] bArr, ECParameterSpec eCParameterSpec) throws Exception {
        if (bArr.length != 65 || bArr[0] != 4) {
            throw new Exception("bad key from the hub");
        }
        return KeyFactory.getInstance("EC").generatePublic(new ECPublicKeySpec(new ECPoint(new BigInteger(1, Arrays.copyOfRange(bArr, 1, 33)), new BigInteger(1, Arrays.copyOfRange(bArr, 33, 65))), eCParameterSpec));
    }

    static ECParameterSpec p256() throws Exception {
        AlgorithmParameters algorithmParameters = AlgorithmParameters.getInstance("EC");
        algorithmParameters.init(new ECGenParameterSpec("secp256r1"));
        return (ECParameterSpec) algorithmParameters.getParameterSpec(ECParameterSpec.class);
    }

    public static Hello helloStart(String str, Signer signer, double d) throws Exception {
        KeyPairGenerator keyPairGenerator = KeyPairGenerator.getInstance("EC");
        keyPairGenerator.initialize(new ECGenParameterSpec("secp256r1"));
        Hello hello = new Hello();
        hello.eph = keyPairGenerator.generateKeyPair();
        String b64 = b64(raw((ECPublicKey) hello.eph.getPublic()));
        String format = String.format(Locale.ROOT, "%.3f", Double.valueOf(d));
        hello.t1 = "lb2-hello|" + str + "|" + b64 + "|" + format;
        byte[] sign = signer.sign(utf8(hello.t1));
        hello.body = "{\"d\":" + q(str) + ",\"e\":" + q(b64) + ",\"t\":" + q(format) + ",\"s\":" + q(b64(sign)) + "}";
        return hello;
    }

    public static Session helloFinish(Hello hello, String str, String str2, String str3, String str4, int i, long j) throws Exception {
        String str5 = hello.t1 + "|" + str + "|" + str2;
        PublicKey generatePublic = KeyFactory.getInstance("RSA").generatePublic(new RSAPublicKeySpec(new BigInteger(1, unb64(str4)), BigInteger.valueOf(i)));
        Signature signature = Signature.getInstance("SHA256withRSA");
        signature.initVerify(generatePublic);
        signature.update(utf8(str5));
        if (!signature.verify(unb64(str3))) {
            throw new Exception("the hub's signature is wrong: this is not your hub");
        }
        KeyAgreement keyAgreement = KeyAgreement.getInstance("ECDH");
        keyAgreement.init(hello.eph.getPrivate());
        keyAgreement.doPhase(fromRaw(unb64(str), ((ECPublicKey) hello.eph.getPublic()).getParams()), true);
        byte[] hkdf = hkdf(keyAgreement.generateSecret(), sha256(utf8(str5)), utf8("lb2 session keys"), 64);
        Session session = new Session();
        session.sid = str2;
        session.c2s = Arrays.copyOf(hkdf, 32);
        session.s2c = Arrays.copyOfRange(hkdf, 32, 64);
        session.exp = System.currentTimeMillis() + (Math.max(60L, j - 60) * 1000);
        return session;
    }

    public static String q(String str) {
        StringBuilder sb = new StringBuilder("\"");
        for (char c : str.toCharArray()) {
            if (c == '\"' || c == '\\') {
                sb.append('\\').append(c);
            } else if (c < ' ') {
                sb.append(String.format("\\u%04x", Integer.valueOf(c)));
            } else {
                sb.append(c);
            }
        }
        return sb.append('\"').toString();
    }

    private static int rotl(int i, int i2) {
        return (i >>> (32 - i2)) | (i << i2);
    }

    private static int le32(byte[] bArr, int i) {
        return ((bArr[i + 3] & 255) << 24) | (bArr[i] & 255) | ((bArr[i + 1] & 255) << 8) | ((bArr[i + 2] & 255) << 16);
    }

    private static void block(byte[] bArr, int i, byte[] bArr2, byte[] bArr3) {
        int[] iArr = new int[16];
        iArr[0] = 1634760805;
        iArr[1] = 857760878;
        iArr[2] = 2036477234;
        iArr[3] = 1797285236;
        for (int i2 = 0; i2 < 8; i2++) {
            iArr[i2 + 4] = le32(bArr, i2 * 4);
        }
        iArr[12] = i;
        iArr[13] = le32(bArr2, 0);
        int i3 = 4;
        int i4 = 14;
        iArr[14] = le32(bArr2, 4);
        iArr[15] = le32(bArr2, 8);
        int[] iArr2 = (int[]) iArr.clone();
        int i5 = 0;
        while (i5 < 10) {
            qr(iArr2, 0, i3, 8, 12);
            qr(iArr2, 1, 5, 9, 13);
            qr(iArr2, 2, 6, 10, i4);
            qr(iArr2, 3, 7, 11, 15);
            qr(iArr2, 0, 5, 10, 15);
            qr(iArr2, 1, 6, 11, 12);
            qr(iArr2, 2, 7, 8, 13);
            qr(iArr2, 3, 4, 9, 14);
            i5++;
            i4 = 14;
            i3 = 4;
        }
        for (int i6 = 0; i6 < 16; i6++) {
            int i7 = iArr2[i6] + iArr[i6];
            int i8 = i6 * 4;
            bArr3[i8] = (byte) i7;
            bArr3[i8 + 1] = (byte) (i7 >>> 8);
            bArr3[i8 + 2] = (byte) (i7 >>> 16);
            bArr3[i8 + 3] = (byte) (i7 >>> 24);
        }
    }

    private static void qr(int[] iArr, int i, int i2, int i3, int i4) {
        iArr[i] = iArr[i] + iArr[i2];
        iArr[i4] = rotl(iArr[i4] ^ iArr[i], 16);
        iArr[i3] = iArr[i3] + iArr[i4];
        iArr[i2] = rotl(iArr[i2] ^ iArr[i3], 12);
        iArr[i] = iArr[i] + iArr[i2];
        iArr[i4] = rotl(iArr[i] ^ iArr[i4], 8);
        iArr[i3] = iArr[i3] + iArr[i4];
        iArr[i2] = rotl(iArr[i2] ^ iArr[i3], 7);
    }

    private static byte[] chacha(byte[] bArr, int i, byte[] bArr2, byte[] bArr3) {
        byte[] bArr4 = new byte[bArr3.length];
        byte[] bArr5 = new byte[64];
        for (int i2 = 0; i2 < bArr3.length; i2 += 64) {
            block(bArr, (i2 / 64) + i, bArr2, bArr5);
            for (int i3 = 0; i3 < 64; i3++) {
                int i4 = i2 + i3;
                if (i4 < bArr3.length) {
                    bArr4[i4] = (byte) (bArr3[i4] ^ bArr5[i3]);
                }
            }
        }
        return bArr4;
    }

    private static BigInteger leInt(byte[] bArr, int i, int i2) {
        byte[] bArr2 = new byte[i2];
        for (int i3 = 0; i3 < i2; i3++) {
            bArr2[i3] = bArr[((i + i2) - 1) - i3];
        }
        return new BigInteger(1, bArr2);
    }

    private static byte[] poly(byte[] bArr, byte[] bArr2) {
        BigInteger and = leInt(bArr, 0, 16).and(new BigInteger("0ffffffc0ffffffc0ffffffc0fffffff", 16));
        BigInteger leInt = leInt(bArr, 16, 16);
        BigInteger bigInteger = BigInteger.ZERO;
        for (int i = 0; i < bArr2.length; i += 16) {
            int min = Math.min(16, bArr2.length - i);
            int i2 = min + 1;
            byte[] bArr3 = new byte[i2];
            System.arraycopy(bArr2, i, bArr3, 0, min);
            bArr3[min] = 1;
            bigInteger = bigInteger.add(leInt(bArr3, 0, i2)).multiply(and).mod(P1305);
        }
        byte[] byteArray = bigInteger.add(leInt).toByteArray();
        byte[] bArr4 = new byte[16];
        for (int i3 = 0; i3 < 16 && i3 < byteArray.length; i3++) {
            bArr4[i3] = byteArray[(byteArray.length - 1) - i3];
        }
        return bArr4;
    }

    private static byte[] macData(byte[] bArr, byte[] bArr2) {
        int length = (16 - (bArr.length % 16)) % 16;
        int length2 = bArr.length + length + bArr2.length + ((16 - (bArr2.length % 16)) % 16) + 16;
        byte[] bArr3 = new byte[length2];
        System.arraycopy(bArr, 0, bArr3, 0, bArr.length);
        System.arraycopy(bArr2, 0, bArr3, bArr.length + length, bArr2.length);
        long length3 = bArr.length;
        long length4 = bArr2.length;
        int i = length2 - 16;
        for (int i2 = 0; i2 < 8; i2++) {
            int i3 = i2 * 8;
            bArr3[i + i2] = (byte) (length3 >>> i3);
            bArr3[8 + i + i2] = (byte) (length4 >>> i3);
        }
        return bArr3;
    }

    public static byte[] seal(byte[] bArr, byte[] bArr2, byte[] bArr3, byte[] bArr4) {
        byte[] bArr5 = new byte[64];
        block(bArr, 0, bArr2, bArr5);
        byte[] chacha = chacha(bArr, 1, bArr2, bArr3);
        byte[] poly = poly(Arrays.copyOf(bArr5, 32), macData(bArr4, chacha));
        byte[] copyOf = Arrays.copyOf(chacha, chacha.length + 16);
        System.arraycopy(poly, 0, copyOf, chacha.length, 16);
        return copyOf;
    }

    public static byte[] open(byte[] bArr, byte[] bArr2, byte[] bArr3, byte[] bArr4) throws Exception {
        if (bArr3.length < 16) {
            throw new Exception("too short");
        }
        byte[] copyOf = Arrays.copyOf(bArr3, bArr3.length - 16);
        byte[] copyOfRange = Arrays.copyOfRange(bArr3, bArr3.length - 16, bArr3.length);
        byte[] bArr5 = new byte[64];
        block(bArr, 0, bArr2, bArr5);
        if (!MessageDigest.isEqual(poly(Arrays.copyOf(bArr5, 32), macData(bArr4, copyOf)), copyOfRange)) {
            throw new Exception("the answer was tampered with");
        }
        return chacha(bArr, 1, bArr2, copyOf);
    }
}
