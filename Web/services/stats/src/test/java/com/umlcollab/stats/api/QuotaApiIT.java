package com.umlcollab.stats.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.stats.infra.redis.QuotaKeys;
import com.umlcollab.stats.support.ApiTestBase;
import com.umlcollab.stats.support.HttpTestClient.Response;
import java.time.Instant;
import java.time.LocalDate;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.redis.core.StringRedisTemplate;
import tools.jackson.databind.JsonNode;

/**
 * The quota as the AI service and the gateway keep it in Redis: this service reads today's counter and writes the
 * per-user limit, as the plain decimal string the other two parse.
 */
class QuotaApiIT extends ApiTestBase {

	@Autowired
	private StringRedisTemplate redis;

	@Test
	void showsTodaysCounterAgainstTheDefaultLimit() {
		UUID user = UUID.randomUUID();
		redis.opsForValue().set(QuotaKeys.tokens(user, Instant.now(), VIETNAM), "1200");
		// Yesterday's counter is not today's.
		redis.opsForValue().set(QuotaKeys.tokens(user, Instant.now().minusSeconds(86_400), VIETNAM), "4000");

		Response response = http.get("/stats/me/quota", as(user));

		assertThat(response.status()).as(response.body()).isEqualTo(200);
		JsonNode body = response.json();
		assertThat(body.path("userId").asString()).isEqualTo(user.toString());
		assertThat(body.path("used").asLong()).isEqualTo(1200);
		assertThat(body.path("limit").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(body.path("remaining").asLong()).isEqualTo(DEFAULT_LIMIT - 1200);
		assertThat(body.path("overridden").asBoolean()).isFalse();
		Instant midnight = LocalDate.now(VIETNAM).plusDays(1).atStartOfDay(VIETNAM).toInstant();
		assertThat(Instant.parse(body.path("resetsAt").asString())).isEqualTo(midnight);
	}

	@Test
	void aUserWithoutCallsHasUsedNothing() {
		JsonNode body = http.get("/stats/me/quota", as(UUID.randomUUID())).json();

		assertThat(body.path("used").asLong()).isZero();
		assertThat(body.path("remaining").asLong()).isEqualTo(DEFAULT_LIMIT);
	}

	@Test
	void anAdministratorSetsAndClearsAUsersOwnLimit() {
		UUID user = UUID.randomUUID();
		redis.opsForValue().set(QuotaKeys.tokens(user, Instant.now(), VIETNAM), "3000");

		Response set = http.putJson("/stats/admin/quotas/" + user, Map.of("dailyTokenLimit", 2000), asAdmin());

		assertThat(set.status()).as(set.body()).isEqualTo(200);
		assertThat(set.json().path("limit").asLong()).isEqualTo(2000);
		assertThat(set.json().path("overridden").asBoolean()).isTrue();
		assertThat(set.json().path("remaining").asLong()).as("over the limit is nothing left, not less").isZero();
		assertThat(redis.opsForValue().get("quota:limit:" + user)).isEqualTo("2000");
		assertThat(redis.getExpire("quota:limit:" + user)).as("a limit does not expire").isEqualTo(-1);
		JsonNode mine = http.get("/stats/me/quota", as(user)).json();
		assertThat(mine.path("limit").asLong()).isEqualTo(2000);
		JsonNode listed = http.get("/stats/admin/quotas", asAdmin()).json();
		assertThat(listed.path("defaultLimit").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(listed.path("overrides").toString()).contains(user.toString());

		Response cleared = http.delete("/stats/admin/quotas/" + user, asAdmin());

		assertThat(cleared.status()).isEqualTo(200);
		assertThat(cleared.json().path("limit").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(cleared.json().path("overridden").asBoolean()).isFalse();
		assertThat(redis.hasKey("quota:limit:" + user)).isFalse();
		assertThat(http.get("/stats/admin/quotas", asAdmin()).body()).doesNotContain(user.toString());
	}

	@Test
	void zeroIsALimitNotAnAbsenceOfOne() {
		UUID user = UUID.randomUUID();

		http.putJson("/stats/admin/quotas/" + user, Map.of("dailyTokenLimit", 0), asAdmin());

		JsonNode body = http.get("/stats/admin/quotas/" + user, asAdmin()).json();
		assertThat(body.path("limit").asLong()).isZero();
		assertThat(body.path("overridden").asBoolean()).isTrue();
		assertThat(redis.opsForValue().get("quota:limit:" + user)).isEqualTo("0");
	}

	@Test
	void aLimitThatIsNotANumberCountsAsNoLimitAsAtTheGateway() {
		UUID user = UUID.randomUUID();
		redis.opsForValue().set("quota:limit:" + user, "lots");

		JsonNode body = http.get("/stats/me/quota", as(user)).json();

		assertThat(body.path("limit").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(body.path("overridden").asBoolean()).isFalse();
	}

	@Test
	void refusesALimitThatIsMissingNegativeOrNotANumber() {
		String path = "/stats/admin/quotas/" + UUID.randomUUID();

		assertThat(http.putJson(path, Map.of(), asAdmin()).problemCode()).isEqualTo("validation");
		assertThat(http.putJson(path, Map.of("dailyTokenLimit", -1), asAdmin()).problemCode())
			.isEqualTo("validation");
		assertThat(http.putJson(path, Map.of("dailyTokenLimit", 2_000_000_000L), asAdmin()).status()).isEqualTo(400);
		assertThat(http.putRaw(path, "{\"dailyTokenLimit\":\"many\"}", asAdmin()).status()).isEqualTo(400);
		assertThat(http.putJson("/stats/admin/quotas/not-a-uuid", Map.of("dailyTokenLimit", 1), asAdmin()).status())
			.isEqualTo(400);
	}

	@Test
	void anAdministratorSetsAndResetsALimitByTheUsersEmail() {
		String email = "quota+" + System.nanoTime() + "@uml.local";
		UUID user = auth.account(email);
		redis.opsForValue().set(QuotaKeys.tokens(user, Instant.now(), VIETNAM), "700");

		// Typed with capitals, as an administrator might: the auth service compares emails case-insensitively.
		Response set = http.putJson("/stats/admin/quota", Map.of("email", email.toUpperCase(), "dailyTokenLimit", 1500),
				asAdmin());

		assertThat(set.status()).as(set.body()).isEqualTo(200);
		assertThat(set.json().path("userId").asString()).isEqualTo(user.toString());
		assertThat(set.json().path("limit").asLong()).isEqualTo(1500);
		assertThat(set.json().path("used").asLong()).isEqualTo(700);
		assertThat(redis.opsForValue().get("quota:limit:" + user)).isEqualTo("1500");
		// The overrides list names the account by email.
		JsonNode listed = http.get("/stats/admin/quotas", asAdmin()).json();
		assertThat(listed.path("overrides").valueStream()
			.filter(entry -> entry.path("userId").asString().equals(user.toString()))
			.map(entry -> entry.path("email").asString())).containsExactly(email);

		assertThat(set.json().path("overridden").asBoolean()).isTrue();
		assertThat(set.json().path("email").asString()).isEqualTo(email);

		Response reset = http.postJson("/stats/admin/quota/reset", Map.of("email", email), asAdmin());

		assertThat(reset.status()).as(reset.body()).isEqualTo(200);
		assertThat(reset.json().path("limit").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(redis.hasKey("quota:limit:" + user)).isFalse();
	}

	@Test
	void answersNotFoundForAnEmailNobodyHas() {
		Response set = http.putJson("/stats/admin/quota",
				Map.of("email", "nobody-" + System.nanoTime() + "@uml.local", "dailyTokenLimit", 10), asAdmin());

		assertThat(set.status()).isEqualTo(404);
		assertThat(set.problemCode()).isEqualTo("not-found");
	}

	@Test
	void refusesSomethingThatIsNotAnEmail() {
		Response set = http.putJson("/stats/admin/quota", Map.of("email", "not an email", "dailyTokenLimit", 10),
				asAdmin());

		assertThat(set.status()).isEqualTo(400);
	}

	@Test
	void saysTheAuthServiceIsDownRatherThanThatNobodyHasTheEmail() {
		auth.breakDirectory();

		Response set = http.putJson("/stats/admin/quota", Map.of("email", "someone@uml.local", "dailyTokenLimit", 10),
				asAdmin());

		assertThat(set.status()).isEqualTo(503);
	}

	@Test
	void keepsSettingALimitByEmailForAdministrators() {
		String email = "member-" + System.nanoTime() + "@uml.local";
		auth.account(email);

		Response set = http.putJson("/stats/admin/quota", Map.of("email", email, "dailyTokenLimit", 10),
				as(UUID.randomUUID()));

		assertThat(set.status()).isEqualTo(403);
	}
}
