package com.umlcollab.auth.infra.security;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.KeyPair;
import java.security.KeyPairGenerator;
import java.util.Base64;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

/** The PEM files written by infra/scripts/gen-jwt-keys.sh and by the stack setup script must both load. */
class PemKeysTest {

	private static KeyPair keyPair;

	@TempDir
	Path directory;

	@BeforeAll
	static void generateKeyPair() throws Exception {
		KeyPairGenerator generator = KeyPairGenerator.getInstance("RSA");
		generator.initialize(2048);
		keyPair = generator.generateKeyPair();
	}

	@Test
	void readsAKeyPairBackFromPemFiles() throws Exception {
		Path privateKey = write("private.pem", "PRIVATE KEY", keyPair.getPrivate().getEncoded());
		Path publicKey = write("public.pem", "PUBLIC KEY", keyPair.getPublic().getEncoded());

		assertThat(PemKeys.readPrivate(privateKey)).isEqualTo(keyPair.getPrivate());
		assertThat(PemKeys.readPublic(publicKey)).isEqualTo(keyPair.getPublic());
	}

	@Test
	void refusesAFileWithoutTheExpectedBlock() throws Exception {
		Path file = Files.writeString(directory.resolve("empty.pem"), "-----BEGIN CERTIFICATE-----\n");

		assertThatThrownBy(() -> PemKeys.readPublic(file)).isInstanceOf(IOException.class)
				.hasMessageContaining("PUBLIC KEY");
	}

	private Path write(String name, String label, byte[] der) throws IOException {
		String body = Base64.getMimeEncoder(64, "\n".getBytes()).encodeToString(der);
		return Files.writeString(directory.resolve(name),
				"-----BEGIN %s-----\n%s\n-----END %s-----\n".formatted(label, body, label));
	}
}
