package io.github.ispaure.commonutils;

import java.security.GeneralSecurityException;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.Signature;
import java.security.spec.ECGenParameterSpec;

public final class RoomIdentity {
    private final KeyPair key;

    public RoomIdentity() throws GeneralSecurityException {
        KeyPairGenerator generator = KeyPairGenerator.getInstance("EC");
        generator.initialize(new ECGenParameterSpec("secp256r1"));
        key = generator.generateKeyPair();
    }

    public byte[] privatePKCS8() {
        return key.getPrivate().getEncoded();
    }

    public byte[] publicSPKI() {
        return key.getPublic().getEncoded();
    }

    public byte[] signature(byte[] data) throws GeneralSecurityException {
        Signature signature = Signature.getInstance("SHA256withECDSA");
        signature.initSign(key.getPrivate());
        signature.update(data);
        return signature.sign();
    }
}
