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
		redis.opsForValue().set(key, Long.toString(value), Duration.ofHours(1)).block();
	}

	@Test
	void refusesANewJobOnceTheQuotaIsUsedUp() {
		UUID user = UUID.randomUUID();
		set(AiQuotaKeys.tokens(user.toString(), Instant.now()), DEFAULT_LIMIT);

		Response response = http.post("/api/ai/jobs", bearer(auth.accessToken(user)));

		assertThat(response.status()).isEqualTo(429);
		assertThat(response.problemCode()).isEqualTo("quota-exceeded");
		assertThat(response.header("Retry-After")).hasValueSatisfying(seconds -> assertThat(Long.parseLong(seconds))
			.isBetween(1L, 24L * 3600));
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

		assertThat(http.post("/api/ai/jobs", bearer(auth.accessToken(lowered))).status()).isEqualTo(429);
		assertThat(http.post("/api/ai/jobs", bearer(auth.accessToken(raised))).status()).isEqualTo(503);
	}

	@Test
	void eachAccountHasItsOwnCounter() {
		UUID spent = UUID.randomUUID();
		set(AiQuotaKeys.tokens(spent.toString(), Instant.now()), DEFAULT_LIMIT);

		assertThat(http.post("/api/ai/jobs", bearer(auth.accessToken(spent))).status()).isEqualTo(429);
		assertThat(http.post("/api/ai/jobs", signedIn()).status()).isEqualTo(503);
	}
}
