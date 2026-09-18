package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import org.junit.jupiter.api.Test;

/**
 * The AI service arrives in a later milestone. Its route exists already, and a call to it says plainly that the
 * feature is unavailable — the gateway never answers on behalf of a service that is not there.
 */
class DownstreamUnavailableApiIT extends GatewayTestBase {

	@Test
	void reportsAServiceThatIsNotRunning() {
		Response response = http.get("/api/ai/jobs", signedIn());

		assertThat(response.status()).isEqualTo(503);
		assertThat(response.problemCode()).isEqualTo("service-unavailable");
	}

	@Test
	void doesNotInventAnAnswer() {
		Response response = http.post("/api/ai/jobs", signedIn());

		assertThat(response.status()).isEqualTo(503);
		assertThat(response.json().has("jobId")).isFalse();
	}

	@Test
	void keepsServingTheServicesThatAreUp() {
		assertThat(http.get("/api/projects", signedIn()).status()).isEqualTo(200);
	}
}
