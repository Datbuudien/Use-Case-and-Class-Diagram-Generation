package com.umlcollab.stats.infra.redis;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import java.time.ZoneId;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/** The same vector as the gateway's AiQuotaKeysTest and services/ai's tests/test_usage.py. */
class QuotaKeysTest {

	private static final ZoneId VIETNAM = ZoneId.of("Asia/Ho_Chi_Minh");

	@Test
	void countsTokensOnTheVietnameseDay() {
		assertThat(QuotaKeys.tokens("u1", Instant.parse("2026-09-15T17:30:00Z"), VIETNAM))
			.isEqualTo("quota:tokens:u1:20260916");
		assertThat(QuotaKeys.tokens("u1", Instant.parse("2026-09-15T16:59:59Z"), VIETNAM))
			.isEqualTo("quota:tokens:u1:20260915");
	}

	@Test
	void keepsTheLimitOfAUserUnderTheirId() {
		UUID user = UUID.fromString("7b0f2d0e-0000-4000-8000-000000000001");

		assertThat(QuotaKeys.limit(user)).isEqualTo("quota:limit:7b0f2d0e-0000-4000-8000-000000000001");
	}
}
