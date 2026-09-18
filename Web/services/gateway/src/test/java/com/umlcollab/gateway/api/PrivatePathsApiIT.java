package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import com.umlcollab.gateway.support.TestDownstreams;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/**
 * Internal APIs and management endpoints are not merely unauthorised from outside — they do not exist. The answer is
 * the same 404 whether the caller is signed in or not, so probing the gateway teaches nobody anything.
 */
class PrivatePathsApiIT extends GatewayTestBase {

	@ParameterizedTest
	@ValueSource(strings = { "/internal/tokens/collab", "/api/auth/internal/tokens/collab",
			"/api/projects/internal/access", "/actuator/env", "/actuator/prometheus", "/actuator/beans",
			"/api/projects/%2e%2e/internal/access" })
	void answers404AndForwardsNothing(String path) {
		Response response = http.get(path, signedIn());

		assertThat(response.status()).as(path).isEqualTo(404);
		assertThat(TestDownstreams.AUTH.received()).isEmpty();
		assertThat(TestDownstreams.PROJECT.received()).isEmpty();
	}

	@Test
	void answersTheSame404WithoutAToken() {
		Response response = http.get("/internal/tokens/collab", Map.of());

		assertThat(response.status()).isEqualTo(404);
		assertThat(response.problemCode()).isEqualTo("not-found");
	}

	@Test
	void stillAnswersItsOwnHealthProbe() {
		Response response = http.get("/actuator/health", Map.of());

		assertThat(response.status()).isEqualTo(200);
	}

	@Test
	void stillAnswersTheReadinessProbeComposeUses() {
		Response response = http.get("/actuator/health/readiness", Map.of());

		assertThat(response.status()).isEqualTo(200);
	}
}
