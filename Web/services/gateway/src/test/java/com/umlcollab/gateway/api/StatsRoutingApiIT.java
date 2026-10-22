package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.support.FakeDownstream.Received;
import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import com.umlcollab.gateway.support.TestDownstreams;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/**
 * The statistics endpoints behind /api/stats: a user's own figures and a project's for every signed-in user (the
 * stats service checks project membership), everything under /api/stats/admin for administrators only.
 */
class StatsRoutingApiIT extends GatewayTestBase {

	@Test
	void sendsAUsersOwnFiguresOnWithTheQueryIntact() {
		Response usage = http.get("/api/stats/me/usage?granularity=week&from=2026-10-01", signedIn());
		Response quota = http.get("/api/stats/me/quota", signedIn());

		assertThat(usage.status()).isEqualTo(200);
		assertThat(quota.status()).isEqualTo(200);
		List<Received> received = TestDownstreams.STATS.received();
		assertThat(received).extracting(Received::path).containsExactly("/stats/me/usage", "/stats/me/quota");
	}

	@Test
	void leavesTheMembershipCheckOfProjectUsageToTheStatsService() {
		UUID project = UUID.randomUUID();
		UUID user = UUID.randomUUID();

		Response response = http.get("/api/stats/projects/" + project + "/usage", bearer(auth.accessToken(user)));

		assertThat(response.status()).isEqualTo(200);
		Received received = TestDownstreams.STATS.lastRequest();
		assertThat(received.path()).isEqualTo("/stats/projects/" + project + "/usage");
		// The token travels on: the stats service reads the caller from it, not from the relayed header.
		assertThat(received.header("Authorization")).isPresent();
		assertThat(received.header("X-User-Id")).contains(user.toString());
	}

	@Test
	void letsAnAdministratorManageQuotaLimits() {
		Map<String, String> admin = bearer(auth.adminToken(UUID.randomUUID()));
		String path = "/api/stats/admin/quotas/" + UUID.randomUUID();

		assertThat(http.get("/api/stats/admin/overview?from=2026-10-01&to=2026-10-22", admin).status())
			.isEqualTo(200);
		assertThat(http.putJson(path, "{\"dailyTokenLimit\":1000}", admin).status()).isEqualTo(200);
		assertThat(http.delete(path, admin).status()).isEqualTo(200);

		assertThat(TestDownstreams.STATS.received()).extracting(Received::method).containsExactly("GET", "PUT",
				"DELETE");
	}

	@Test
	void keepsAnOrdinaryUserOutOfEveryAdminEndpointAndMethod() {
		Map<String, String> user = signedIn();
		String path = "/api/stats/admin/quotas/" + UUID.randomUUID();

		List<Response> responses = List.of(http.get("/api/stats/admin/overview", user),
				http.get("/api/stats/admin/quotas", user), http.putJson(path, "{\"dailyTokenLimit\":1}", user),
				http.delete(path, user));

		assertThat(responses).extracting(Response::status).containsOnly(403);
		assertThat(TestDownstreams.STATS.received()).isEmpty();
	}

	/**
	 * Spellings of the admin path that a lenient router or service could resolve to it. Whatever the gateway does with
	 * them, none may reach the stats service as its admin path for a user without the role. Paths are matched case
	 * sensitively on both sides, so {@code /stats/ADMIN/…} is no admin path there either (the stats service's
	 * AccessApiIT checks that it answers 404).
	 */
	@Test
	void noSpellingOfTheAdminPathSlipsPastTheRoleCheck() {
		Map<String, String> user = signedIn();

		for (String path : List.of("/api/stats//admin/overview", "/api/stats/./admin/overview",
				"/api/stats/me/../admin/overview", "/api/stats/admin;x=1/overview", "/api/stats/%61dmin/overview",
				"/api/stats/admin%2Foverview", "/api/stats/ADMIN/overview", "/api/stats/admin/")) {
			Response response = http.get(path, user);

			List<String> forwarded = TestDownstreams.STATS.received()
				.stream()
				.map(Received::path)
				.filter(received -> received.startsWith("/stats/admin"))
				.toList();
			assertThat(forwarded).as("%s answered %d", path, response.status()).isEmpty();
		}
	}
}
