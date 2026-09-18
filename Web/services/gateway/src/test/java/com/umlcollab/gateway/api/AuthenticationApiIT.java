package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import com.umlcollab.gateway.support.TestDownstreams;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/** Who gets in, and what a refusal looks like. */
class AuthenticationApiIT extends GatewayTestBase {

	@Test
	void refusesACallWithoutAToken() {
		Response response = http.get("/api/projects", Map.of());

		assertThat(response.status()).isEqualTo(401);
		assertThat(response.problemCode()).isEqualTo("unauthorized");
		assertThat(TestDownstreams.PROJECT.received()).isEmpty();
	}

	/**
	 * A collaboration token is signed by the same key and issued by the same service; only the audience says it is
	 * meant for the WebSocket. Without that check, the five-minute WebSocket ticket would open the whole API.
	 */
	@Test
	void refusesATokenMeantForTheCollaborationSocket() {
		Response response = http.get("/api/projects", bearer(auth.collabToken(UUID.randomUUID())));

		assertThat(response.status()).isEqualTo(401);
		assertThat(TestDownstreams.PROJECT.received()).isEmpty();
	}

	@Test
	void refusesAnExpiredToken() {
		Response response = http.get("/api/projects", bearer(auth.expiredToken(UUID.randomUUID())));

		assertThat(response.status()).isEqualTo(401);
	}

	@Test
	void refusesATokenSignedForAnotherIssuer() {
		Response response = http.get("/api/projects", bearer(auth.tokenOfAnotherIssuer(UUID.randomUUID())));

		assertThat(response.status()).isEqualTo(401);
	}

	@Test
	void refusesSomethingThatIsNotATokenAtAll() {
		Response response = http.get("/api/projects", bearer("not.a.token"));

		assertThat(response.status()).isEqualTo(401);
	}

	@Test
	void keepsTheAdminDashboardForAdmins() {
		Response asUser = http.get("/api/stats/admin/summary", signedIn());

		assertThat(asUser.status()).isEqualTo(403);
		assertThat(asUser.problemCode()).isEqualTo("forbidden");
		assertThat(TestDownstreams.STATS.received()).isEmpty();
	}

	@Test
	void letsAnAdminSeeTheAdminDashboard() {
		Response response = http.get("/api/stats/admin/summary", bearer(auth.adminToken(UUID.randomUUID())));

		assertThat(response.status()).isEqualTo(200);
		assertThat(TestDownstreams.STATS.lastRequest().path()).isEqualTo("/stats/admin/summary");
	}

	@Test
	void letsAnOrdinarySignedInUserSeeTheirOwnFigures() {
		Response response = http.get("/api/stats/me", signedIn());

		assertThat(response.status()).isEqualTo(200);
		assertThat(TestDownstreams.STATS.lastRequest().path()).isEqualTo("/stats/me");
	}
}
