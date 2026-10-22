package com.umlcollab.gateway.quota;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Instant;
import org.junit.jupiter.api.Test;

/** The same vector as services/ai/tests/test_usage.py: both sides must name the same counter for the same day. */
class AiQuotaKeysTest {

	@Test
	void countsByTheVietnameseCalendarDay() {
		assertThat(AiQuotaKeys.tokens("u1", Instant.parse("2026-09-15T17:30:00Z"))).isEqualTo("quota:tokens:u1:20260916");
		assertThat(AiQuotaKeys.tokens("u1", Instant.parse("2026-09-15T16:59:00Z"))).isEqualTo("quota:tokens:u1:20260915");
		assertThat(AiQuotaKeys.tokens("u1", Instant.parse("2026-09-15T23:30:00Z"))).isEqualTo("quota:tokens:u1:20260916");
	}

	@Test
	void resetsAtTheNextMidnightInVietnam() {
		assertThat(AiQuotaKeys.resetsAt(Instant.parse("2026-09-15T17:30:00Z")))
			.isEqualTo(Instant.parse("2026-09-16T17:00:00Z"));
		assertThat(AiQuotaKeys.resetsAt(Instant.parse("2026-09-15T23:30:00Z")))
			.isEqualTo(Instant.parse("2026-09-16T17:00:00Z"));
	}

	@Test
	void writesTheResetTimeAsTheAiServiceDoes() {
		assertThat(AiQuotaKeys.resetsAtText(Instant.parse("2026-09-15T23:30:00Z"))).isEqualTo("2026-09-17T00:00:00+07:00");
	}

	@Test
	void namesThePerUserLimit() {
		assertThat(AiQuotaKeys.limit("u1")).isEqualTo("quota:limit:u1");
	}
}
