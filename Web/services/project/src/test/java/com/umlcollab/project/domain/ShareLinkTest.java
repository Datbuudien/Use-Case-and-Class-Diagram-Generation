package com.umlcollab.project.domain;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class ShareLinkTest {

	private static final Instant NOW = Instant.parse("2026-09-18T10:00:00Z");

	@Test
	void isUsableUntilItExpires() {
		ShareLink link = link(NOW.plus(Duration.ofDays(7)));

		assertThat(link.isActive(NOW)).isTrue();
		assertThat(link.isActive(NOW.plus(Duration.ofDays(7)))).isFalse();
		assertThat(link.isActive(NOW.plus(Duration.ofDays(8)))).isFalse();
	}

	@Test
	void stopsWorkingTheMomentItIsRevoked() {
		ShareLink link = link(NOW.plus(Duration.ofDays(7)));

		link.revoke(NOW.plus(Duration.ofHours(1)));

		assertThat(link.isActive(NOW.plus(Duration.ofHours(2)))).isFalse();
		assertThat(link.revokedAt()).isEqualTo(NOW.plus(Duration.ofHours(1)));
	}

	@Test
	void revokingTwiceKeepsTheFirstTimestamp() {
		ShareLink link = link(NOW.plus(Duration.ofDays(7)));

		link.revoke(NOW.plus(Duration.ofHours(1)));
		link.revoke(NOW.plus(Duration.ofHours(5)));

		assertThat(link.revokedAt()).isEqualTo(NOW.plus(Duration.ofHours(1)));
	}

	private static ShareLink link(Instant expiresAt) {
		return new ShareLink(UUID.randomUUID(), "hash", ProjectRole.VIEWER, expiresAt, UUID.randomUUID(), NOW);
	}
}
