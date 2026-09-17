package com.umlcollab.auth;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.security.NoSuchAlgorithmException;
import java.util.Base64;
import org.springframework.test.context.DynamicPropertyRegistry;

/**
 * A throw-away RSA key pair for the tests, written as PEM into a temporary directory. No key is ever committed and
 * the developer key pair in infra/secrets is not needed to run the tests.
 */
public final class TestKeys {

	private static final Path DIRECTORY = createDirectory();
	private static final String PRIVATE_KEY = "jwt-private.pem";
	private static final String PUBLIC_KEY = "jwt-public.pem";

	static {
		write();
	}

	private TestKeys() {
	}

	public static void register(DynamicPropertyRegistry registry) {
		registry.add("app.jwt.private-key-path", () -> DIRECTORY.resolve(PRIVATE_KEY).toString());
		registry.add("app.jwt.public-key-path", () -> DIRECTORY.resolve(PUBLIC_KEY).toString());
	}

	private static void write() {
		try {
			KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA");
			generator.initialize(2048);
			KeyPair pair = generator.generateKeyPair();
			Files.writeString(DIRECTORY.resolve(PRIVATE_KEY), pem("PRIVATE KEY", pair.getPrivate().getEncoded()));
			Files.writeString(DIRECTORY.resolve(PUBLIC_KEY), pem("PUBLIC KEY", pair.getPublic().getEncoded()));
		}
		catch (NoSuchAlgorithmException e) {
			throw new IllegalStateException("RSA is always available", e);
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
	}

	private static String pem(String label, byte[] der) {
		String body = Base64.getMimeEncoder(64, System.lineSeparator().getBytes()).encodeToString(der);
		return "-----BEGIN %s-----%n%s%n-----END %s-----%n".formatted(label, body, label);
	}

	private static Path createDirectory() {
		try {
			Path directory = Files.createTempDirectory("uml-auth-test-keys");
			directory.toFile().deleteOnExit();
			return directory;
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
	}
}
