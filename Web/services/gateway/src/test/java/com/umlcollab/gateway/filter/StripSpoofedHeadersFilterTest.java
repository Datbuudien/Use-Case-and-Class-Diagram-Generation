package com.umlcollab.gateway.filter;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

class StripSpoofedHeadersFilterTest {

	@ParameterizedTest
	@ValueSource(strings = { "X-User-Id", "x-user-id", "X-User-Roles", "X-User-Anything-Added-Later",
			"X-Internal-Token", "x-internal-secret", "X-Forwarded-For", "X-Forwarded-Proto", "x-forwarded-host",
			"Forwarded", "X-Real-IP" })
	void dropsWhatAClientMustNotChoose(String header) {
		assertThat(StripSpoofedHeadersFilter.spoofable(header)).as(header).isTrue();
	}

	@ParameterizedTest
	@ValueSource(strings = { "Authorization", "Content-Type", "X-Request-Id", "Cookie", "Origin", "X-Users",
			"X-Internally-Curious" })
	void keepsTheRest(String header) {
		assertThat(StripSpoofedHeadersFilter.spoofable(header)).as(header).isFalse();
	}
}
