package com.umlcollab.stats.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.stats.support.ApiTestBase;
import com.umlcollab.stats.support.HttpTestClient.Response;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.redis.core.StringRedisTemplate;

/**
 * Who may call what. The gateway applies the same rules first; these tests prove the service holds them on its own,
 * for a call that reaches it some other way.
 */
class AccessApiIT extends ApiTestBase {

	private static final List<String> ADMIN_READS = List.of("/stats/admin/overview", "/stats/admin/quotas",
			"/stats/admin/quotas/" + UUID.randomUUID());

	@Autowired
	private StringRedisTemplate redis;

	@Test
	void everyEndpointNeedsAToken() {
		for (String path : List.of("/stats/me/usage", "/stats/me/quota",
				"/stats/projects/" + UUID.randomUUID() + "/usage", "/stats/admin/overview")) {
			assertThat(http.get(path, Map.of()).status()).as(path).isEqualTo(401);
		}
	}

	@Test
	void aCollaborationTokenOpensNothingEvenForAnAdministrator() {
		Map<String, String> collab = bearer(auth.collabToken(UUID.randomUUID()));

		assertThat(http.get("/stats/me/quota", collab).status()).isEqualTo(401);
		assertThat(http.get("/stats/admin/overview", collab).status()).isEqualTo(401);
	}

	@Test
	void anOrdinaryUserIsKeptOutOfTheAdminEndpoints() {
		Map<String, String> user = as(UUID.randomUUID());

		for (String path : ADMIN_READS) {
			assertThat(http.get(path, user).status()).as(path).isEqualTo(403);
		}
	}

	/** The gateway passes some of these on (paths are case sensitive there too); every one of them is refused. */
	@Test
	void noSpellingOfAnAdminPathLetsAnOrdinaryUserIn() {
		Map<String, String> user = as(UUID.randomUUID());

		for (String path : List.of("/stats/ADMIN/overview", "/stats//admin/overview", "/stats/./admin/overview",
				"/stats/me/../admin/overview", "/stats/%61dmin/overview", "/stats/admin;x=1/overview")) {
			assertThat(http.get(path, user).status()).as(path).isIn(400, 401, 403, 404);
		}
	}

	@Test
	void anOrdinaryUserCannotChangeAnybodysLimitNotEvenTheirOwn() {
		UUID user = UUID.randomUUID();

		Response put = http.putJson("/stats/admin/quotas/" + user, Map.of("dailyTokenLimit", 999_999_999),
				as(user));
		redis.opsForValue().set("quota:limit:" + user, "10");
		Response delete = http.delete("/stats/admin/quotas/" + user, as(user));

		assertThat(put.status()).isEqualTo(403);
		assertThat(delete.status()).isEqualTo(403);
		assertThat(redis.opsForValue().get("quota:limit:" + user)).isEqualTo("10");
	}

	@Test
	void anAdministratorGetsIn() {
		for (String path : ADMIN_READS) {
			assertThat(http.get(path, asAdmin()).status()).as(path).isEqualTo(200);
		}
	}

	@Test
	void theApiDescriptionIsPublishedForTheDevelopers() {
		Response docs = http.get("/v3/api-docs", Map.of());

		assertThat(docs.status()).isEqualTo(200);
		assertThat(docs.body()).contains("/stats/me/usage", "/stats/admin/quotas/{userId}",
				"/stats/projects/{projectId}/usage");
	}
}
