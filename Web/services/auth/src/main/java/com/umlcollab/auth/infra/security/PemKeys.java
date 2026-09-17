package com.umlcollab.auth.infra.security;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.security.KeyFactory;
import java.security.interfaces.RSAPrivateKey;
import java.security.interfaces.RSAPublicKey;
import java.security.spec.PKCS8EncodedKeySpec;
import java.security.spec.X509EncodedKeySpec;
import java.util.Base64;

/** Reads the PEM files produced by infra/scripts/gen-jwt-keys.sh (PKCS#8 private, X.509 public). */
public final class PemKeys {

	private PemKeys() {
	}

	public static RSAPrivateKey readPrivate(Path pem) throws IOException, GeneralSecurityException {
		byte[] der = decode(pem, "PRIVATE KEY");
		return (RSAPrivateKey) KeyFactory.getInstance("RSA").generatePrivate(new PKCS8EncodedKeySpec(der));
	}

	public static RSAPublicKey readPublic(Path pem) throws IOException, GeneralSecurityException {
		byte[] der = decode(pem, "PUBLIC KEY");
		return (RSAPublicKey) KeyFactory.getInstance("RSA").generatePublic(new X509EncodedKeySpec(der));
	}

	private static byte[] decode(Path pem, String label) throws IOException {
		String begin = "-----BEGIN " + label + "-----";
		String end = "-----END " + label + "-----";
		String content = Files.readString(pem);
		int from = content.indexOf(begin);
		int to = content.indexOf(end);
		if (from < 0 || to < from) {
			// Wrong file mounted, or a private key where a public one is expected: say so instead of failing on Base64.
			throw new IOException("%s does not contain a %s block".formatted(pem, label));
		}
		String body = content.substring(from + begin.length(), to).replaceAll("\\s", "");
		if (body.isEmpty()) {
			throw new IOException("%s contains an empty %s block".formatted(pem, label));
		}
		return Base64.getDecoder().decode(body);
	}
}
