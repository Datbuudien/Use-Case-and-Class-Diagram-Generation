package com.umlcollab.gateway.filter;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/**
 * The decision table on its own. Everything that could possibly reach an internal API or a management endpoint has to
 * be refused, whichever spelling it arrives in.
 */
class BlockPrivatePathsFilterTest {

	@ParameterizedTest
	@ValueSource(strings = { "/internal/tokens/collab", "/api/projects/internal/x", "/api/auth/../internal/tokens",
			"/INTERNAL/tokens", "/api/Internal/x", "/actuator/env", "/actuator/prometheus", "/api/auth/actuator/env",
			"/actuator", "/api/projects/../../actuator/env" })
	void refusesAnythingPrivate(String path) {
		assertThat(BlockPrivatePathsFilter.blocked(path)).as(path).isTrue();
	}

	@ParameterizedTest
	@ValueSource(strings = { "/api/auth/login", "/api/projects", "/api/projects/7d1f/share-links", "/ws/collab",
			"/actuator/health", "/actuator/health/readiness", "/api/share/abc/redeem" })
	void letsTheRestThrough(String path) {
		assertThat(BlockPrivatePathsFilter.blocked(path)).as(path).isFalse();
	}

	/**
	 * A project name is free text and may well contain the word "internal"; only a path segment counts, and the query
	 * string is never part of the path this filter sees.
	 */
	@ParameterizedTest
	@ValueSource(strings = { "/api/projects/internal-tooling", "/api/projects/my-internal-notes" })
	void doesNotRefuseAWordInsideASegment(String path) {
		assertThat(BlockPrivatePathsFilter.blocked(path)).as(path).isFalse();
	}
}
