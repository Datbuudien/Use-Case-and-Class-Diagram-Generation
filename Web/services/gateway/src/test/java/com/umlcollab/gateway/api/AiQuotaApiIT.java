package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.quota.AiQuotaKeys;
import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import tools.jackson.databind.JsonNode;

/**
 * The daily AI token quota at the edge. The AI service is unreachable in these tests, so a request the quota lets
 * through answers 503 (service-unavailable) and one it stops answers 429 — which tells the two apart without a
 * running AI service.
 */
class AiQuotaApiIT extends GatewayTestBase {

	private static final long DEFAULT_LIMIT = 200_000;

	@Autowired
	private ReactiveStringRedisTemplate redis;

	private void set(String key, long value) {
		set(key, Long.toString(value));
	}

	private void set(String key, String value) {
		redis.opsForValue().set(key, value, Duration.ofHours(1)).block();
	}

	@Test
	void refusesANewJobOnceTheQuotaIsUsedUp() {
		UUID user = UUID.randomUUID();
		set(AiQuotaKeys.tokens(user.toString(), Instant.now()), DEFAULT_LIMIT);

		Response response = http.post("/api/ai/jobs", bearer(auth.accessToken(user)));

		assertThat(response.status()).isEqualTo(429);
		assertThat(response.header("Content-Type")).hasValue("application/problem+json");
		assertThat(response.problemCode()).isEqualTo("quota-exceeded");
		assertThat(response.header("Retry-After")).hasValueSatisfying(seconds -> assertThat(Long.parseLong(seconds))
			.isBetween(1L, 24L * 3600));
		// The same members as the AI service's quota-exceeded problem.
		JsonNode body = response.json();
		assertThat(body.path("title").asString()).isEqualTo("Too Many Requests");
		assertThat(body.path("status").asInt()).isEqualTo(429);
		assertThat(body.path("used").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(body.path("limit").asLong()).isEqualTo(DEFAULT_LIMIT);
		// The exact value at a fixed instant: AiQuotaGatewayFilterFactoryIT.
		assertThat(body.path("resetsAt").asString()).matches("\\d{4}-\\d{2}-\\d{2}T00:00:00\\+07:00");
	}

	@Test
	void letsAJobThroughBelowTheQuota() {
		UUID user = UUID.randomUUID();
		set(AiQuotaKeys.tokens(user.toString(), Instant.now()), DEFAULT_LIMIT - 1);

		assertThat(http.post("/api/ai/jobs", bearer(auth.accessToken(user))).status()).isEqualTo(503);
		assertThat(http.post("/api/ai/jobs", signedIn()).status()).as("no counter yet").isEqualTo(503);
	}

	@Test
	void onlyStartingAJobIsGated() {
		UUID user = UUID.randomUUID();
		set(AiQuotaKeys.tokens(user.toString(), Instant.now()), DEFAULT_LIMIT * 2);
		Map<String, String> token = bearer(auth.accessToken(user));

		assertThat(http.get("/api/ai/jobs?mine=true", token).status()).isEqualTo(503);
		assertThat(http.get("/api/ai/jobs/" + UUID.randomUUID() + "/events", token).status()).isEqualTo(503);
		assertThat(http.post("/api/ai/export/plantuml", token).status()).isEqualTo(503);
	}

	@Test
	void aPerUserLimitOverridesTheDefault() {
		UUID lowered = UUID.randomUUID();
		set(AiQuotaKeys.tokens(lowered.toString(), Instant.now()), 1_000);
		set(AiQuotaKeys.limit(lowered.toString()), 1_000);
		UUID raised = UUID.randomUUID();
		set(AiQuotaKeys.tokens(raised.toString(), Instant.now()), DEFAULT_LIMIT + 5);
		set(AiQuotaKeys.limit(raised.toString()), DEFAULT_LIMIT * 10);

		Response refused = http.post("/api/ai/jobs", bearer(auth.accessToken(lowered)));
		assertThat(refused.status()).isEqualTo(429);
		assertThat(refused.json().path("limit").asLong()).isEqualTo(1_000);
		assertThat(http.post("/api/ai/jobs", bearer(auth.accessToken(raised))).status()).isEqualTo(503);
	}

	@Test
	void aLimitOfZeroBlocksTheAccountOutright() {
		UUID blocked = UUID.randomUUID();
		set(AiQuotaKeys.limit(blocked.toString()), 0);

		Response response = http.post("/api/ai/jobs", bearer(auth.accessToken(blocked)));

		assertThat(response.status()).as("no counter yet").isEqualTo(429);
		assertThat(response.json().path("used").asLong()).isZero();
		assertThat(response.json().path("limit").asLong()).isZero();
	}

	@Test
	void aLimitThatIsNotANumberFallsBackToTheDefault() {
		UUID spent = UUID.randomUUID();
		set(AiQuotaKeys.tokens(spent.toString(), Instant.now()), DEFAULT_LIMIT);
		set(AiQuotaKeys.limit(spent.toString()), "lots");
		UUID within = UUID.randomUUID();
		set(AiQuotaKeys.tokens(within.toString(), Instant.now()), DEFAULT_LIMIT - 1);
		set(AiQuotaKeys.limit(within.toString()), "lots");

		Response refused = http.post("/api/ai/jobs", bearer(auth.accessToken(spent)));
		assertThat(refused.status()).isEqualTo(429);
		assertThat(refused.json().path("limit").asLong()).isEqualTo(DEFAULT_LIMIT);
		assertThat(http.post("/api/ai/jobs", bearer(auth.accessToken(within))).status()).isEqualTo(503);
	}

	@Test
	void eachAccountHasItsOwnCounter() {
		UUID spent = UUID.randomUUID();
		set(AiQuotaKeys.tokens(spent.toString(), Instant.now()), DEFAULT_LIMIT);

		assertThat(http.post("/api/ai/jobs", bearer(auth.accessToken(spent))).status()).isEqualTo(429);
		assertThat(http.post("/api/ai/jobs", signedIn()).status()).isEqualTo(503);
	}
}
