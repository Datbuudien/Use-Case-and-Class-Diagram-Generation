package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.support.FakeDownstream.Received;
import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import com.umlcollab.gateway.support.TestDownstreams;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/** What arrives at the service behind the gateway, and under which path. */
class RoutingApiIT extends GatewayTestBase {

	@Test
	void sendsProjectCallsOnWithoutThePublicPrefix() {
		UUID project = UUID.randomUUID();

		Response response = http.get("/api/projects/" + project, signedIn());

		assertThat(response.status()).isEqualTo(200);
		assertThat(TestDownstreams.PROJECT.lastRequest().path()).isEqualTo("/projects/" + project);
	}

	@Test
	void sendsShareLinksToTheProjectServiceToo() {
		Response response = http.post("/api/share/abc123/redeem", signedIn());

		assertThat(response.status()).isEqualTo(200);
		assertThat(TestDownstreams.PROJECT.lastRequest().path()).isEqualTo("/share/abc123/redeem");
	}

	@Test
	void letsSigningInThroughWithoutAToken() {
		Response response = http.post("/api/auth/login", Map.of());

		assertThat(response.status()).isEqualTo(200);
		assertThat(TestDownstreams.AUTH.lastRequest().path()).isEqualTo("/auth/login");
	}

	@Test
	void tellsTheServiceWhoIsCalling() {
		UUID user = UUID.randomUUID();

		http.get("/api/projects", bearer(auth.accessToken(user)));

		assertThat(TestDownstreams.PROJECT.lastRequest().header("X-User-Id")).contains(user.toString());
	}

	@Test
	void givesEveryRequestAnIdAndReturnsItToTheCaller() {
		Response response = http.get("/api/projects", signedIn());

		String forwarded = TestDownstreams.PROJECT.lastRequest().header("X-Request-Id").orElseThrow();
		assertThat(forwarded).isNotBlank();
		assertThat(response.header("X-Request-Id")).contains(forwarded);
	}

	@Test
	void keepsARequestIdTheClientChoseWhenItIsSafeToLog() {
		http.get("/api/projects", Map.of("Authorization", signedIn().get("Authorization"), "X-Request-Id",
				"trace-12345"));

		assertThat(TestDownstreams.PROJECT.lastRequest().header("X-Request-Id")).contains("trace-12345");
	}

	@Test
	void replacesARequestIdThatHasNoBusinessInALogFile() {
		http.get("/api/projects",
				Map.of("Authorization", signedIn().get("Authorization"), "X-Request-Id", "line1 injected=yes"));

		Received received = TestDownstreams.PROJECT.lastRequest();
		assertThat(received.header("X-Request-Id")).isPresent().get().asString().doesNotContain("injected");
	}
}
