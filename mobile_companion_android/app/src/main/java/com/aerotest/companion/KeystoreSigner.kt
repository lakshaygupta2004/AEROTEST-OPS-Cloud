package com.aerotest.companion

import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.MessageDigest
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * Hardware/OS-backed Android Keystore ECDSA P-256 evidence signer.
 *
 * - Private key never leaves Android Keystore.
 * - Public key (SPKI PEM) can be copied once and enrolled in AEROTEST OPS to enable
 *   cryptographic offline evidence verification.
 */
object KeystoreSigner {
    private const val ANDROID_KEYSTORE = "AndroidKeyStore"
    private const val KEY_ALIAS = "aerotest_companion_ecdsa_p256"

    private fun ensureKeyPair(): KeyStore.PrivateKeyEntry {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        if (!ks.containsAlias(KEY_ALIAS)) {
            val kpg = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, ANDROID_KEYSTORE)
            val spec = KeyGenParameterSpec.Builder(
                KEY_ALIAS,
                KeyProperties.PURPOSE_SIGN or KeyProperties.PURPOSE_VERIFY,
            )
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256)
                .build()
            kpg.initialize(spec)
            kpg.generateKeyPair()
        }
        return ks.getEntry(KEY_ALIAS, null) as KeyStore.PrivateKeyEntry
    }

    fun publicKeyPem(): String {
        val entry = ensureKeyPair()
        val spkiDer = entry.certificate.publicKey.encoded
        val b64 = Base64.encodeToString(spkiDer, Base64.NO_WRAP)
        val lines = b64.chunked(64).joinToString("\n")
        return "-----BEGIN PUBLIC KEY-----\n$lines\n-----END PUBLIC KEY-----"
    }

    fun publicKeyFingerprint(): String {
        val entry = ensureKeyPair()
        val digest = MessageDigest.getInstance("SHA-256").digest(entry.certificate.publicKey.encoded)
        return digest.take(8).joinToString("") { "%02X".format(it) }
    }

    fun signCanonical(canonicalUtf8: String): String {
        val entry = ensureKeyPair()
        val sig = Signature.getInstance("SHA256withECDSA").apply {
            initSign(entry.privateKey)
            update(canonicalUtf8.toByteArray(Charsets.UTF_8))
        }
        return Base64.encodeToString(sig.sign(), Base64.NO_WRAP)
    }

    fun deleteKey() {
        runCatching {
            val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
            if (ks.containsAlias(KEY_ALIAS)) {
                ks.deleteEntry(KEY_ALIAS)
            }
        }
    }
}
