package com.umlcollab.stats.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.stats.support.ApiTestBase;
import com.umlcollab.stats.support.HttpTestClient.Response;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.redis.core.StringRedisTemplate;
import tools.jackson.databind.JsonNode;

/**
 * Every account for the admin page. The fake directory keeps the accounts of every test, so each test searches for a
 * marker of its own; its calls are on days of 2031 that no other test uses.
 */
class AdminUsersApiIT extends ApiTestBase {

	private static final String RANGE = "from=2031-04-07&to=2031-04-08";

	@Autowired
	private StringRedisTemplate redis;

	@Test
	void listsEveryAccountMostTokensFirstThenByEmailWithTheLimitEachIsHeldTo() {
		String marker = "people" + System.nanoTime();
		UUID heavy = auth.account("c-" + marker + "@uml.local");
		UUID light = auth.account("d-" + marker + "@uml.local");
		UUID idle = auth.account("a-" + marker + "@uml.local");
		UUID alsoIdle = auth.account("b-" + marker + "@uml.local");
		record(call(heavy, "2031-04-07T03:00:00Z").tokens(1000, 500));
		record(call(light, "2031-04-08T03:00:00Z").tokens(10, 5));
		record(call(light, "2031-04-08T04:00:00Z").tokens(10, 5));
		// Outside the range: does not count.
		record(call(idle, "2031-04-09T03:00:00Z").tokens(99_999, 99_999));
		redis.opsForValue().set("quota:limit:" + alsoIdle, "0");

		Response response = http.get("/stats/admin/users?" + RANGE + "&q=" + marker.toUpperCase(), asAdmin());

		assertThat(response.status()).as(response.body()).isEqualTo(200);
		JsonNode body = response.json();
		assertThat(body.path("total").asInt()).isEqualTo(4);
		assertThat(body.path("named").asBoolean()).isTrue();
		assertThat(field(body, "userId")).containsExactly(heavy.toString(), light.toString(), idle.toString(),
				alsoIdle.toString());
		JsonNode first = body.path("users").get(0);
		assertThat(first.path("email").asString()).isEqualTo("c-" + marker + "@uml.local");
		assertThat(first.path("tokensIn").asLong()).isEqualTo(1000);
		assertThat(first.path("tokensOut").asLong()).isEqualTo(500);
		assertThat(first.path("limit").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(first.path("overridden").asBoolean()).isFalse();
		assertThat(body.path("users").get(1).path("requests").asLong()).isEqualTo(2);
		JsonNode blocked = body.path("users").get(3);
		assertThat(blocked.path("requests").asLong()).isZero();
		assertThat(blocked.path("limit").asLong()).isZero();
		assertThat(blocked.path("overridden").asBoolean()).isTrue();
	}

	@Test
	void pagesThroughTheList() {
		String marker = "paged" + System.nanoTime();
		for (char c = 'a'; c <= 'e'; c++) {
			auth.account(c + "-" + marker + "@uml.local");
		}

		JsonNode second = http.get("/stats/admin/users?" + RANGE + "&q=" + marker + "&page=1&size=2", asAdmin())
			.json();
		JsonNode beyond = http.get("/stats/admin/users?" + RANGE + "&q=" + marker + "&page=9&size=2", asAdmin())
			.json();

		assertThat(second.path("total").asInt()).isEqualTo(5);
		assertThat(field(second, "email")).containsExactly("c-" + marker + "@uml.local", "d-" + marker + "@uml.local");
		assertThat(beyond.path("total").asInt()).isEqualTo(5);
		assertThat(beyond.path("users").size()).isZero();
	}

	@Test
	void listsOnlyTheAccountsWithUsageWhenTheAuthServiceIsDown() {
		UUID user = auth.account("down" + System.nanoTime() + "@uml.local");
		record(call(user, "2031-04-14T03:00:00Z").tokens(7, 3));
		auth.breakDirectory();

		JsonNode body = http.get("/stats/admin/users?from=2031-04-14&to=2031-04-14", asAdmin()).json();

		assertThat(body.path("named").asBoolean()).isFalse();
		assertThat(field(body, "userId")).containsExactly(user.toString());
		assertThat(body.path("users").get(0).path("email").isNull()).isTrue();
	}

	@Test
	void refusesAPageSizeOutOfBoundsAndAnybodyButAnAdministrator() {
		assertThat(http.get("/stats/admin/users?size=0", asAdmin()).status()).isEqualTo(400);
		assertThat(http.get("/stats/admin/users?size=101", asAdmin()).status()).isEqualTo(400);
		assertThat(http.get("/stats/admin/users?page=-1", asAdmin()).status()).isEqualTo(400);
		assertThat(http.get("/stats/admin/users", as(UUID.randomUUID())).status()).isEqualTo(403);
	}

	private static List<String> field(JsonNode body, String name) {
		return body.path("users").valueStream().map(user -> user.path(name).asString()).toList();
	}
}
