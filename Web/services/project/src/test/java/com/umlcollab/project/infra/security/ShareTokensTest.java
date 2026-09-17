package com.umlcollab.project.infra.security;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Base64;
import org.junit.jupiter.api.Test;

class ShareTokensTest {

	@Test
	void mintsTokensWithFullEntropyAndNoPadding() {
		String token = ShareTokens.newToken();

		assertThat(Base64.getUrlDecoder().decode(token)).hasSize(32);
		assertThat(token).doesNotContain("=").doesNotContain("+").doesNotContain("/");
		assertThat(ShareTokens.newToken()).isNotEqualTo(token);
	}

	@Test
	void hashesTheSameTokenToTheSameDigest() {
		String token = ShareTokens.newToken();

		assertThat(ShareTokens.hash(token)).isEqualTo(ShareTokens.hash(token))
				.hasSize(64)
				.matches("[0-9a-f]+")
				.isNotEqualTo(token);
	}

	@Test
	void hashesDifferentTokensToDifferentDigests() {
		assertThat(ShareTokens.hash(ShareTokens.newToken())).isNotEqualTo(ShareTokens.hash(ShareTokens.newToken()));
	}

	@Test
	void isTheDigestOfAKnownValue() {
		// sha256("uml") — a fixed vector, so a future change of algorithm cannot pass unnoticed.
		assertThat(ShareTokens.hash("uml"))
				.isEqualTo("3b79b5693e0d37115c309e9ae4464a85ac8987ab51a99aa9ad4a6a9b05d8b6a3");
	}
}
