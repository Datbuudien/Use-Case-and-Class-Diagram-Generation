package com.umlcollab.gateway.filter;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.support.GatewayTestBase;
import java.security.Principal;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicBoolean;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.cloud.gateway.filter.GatewayFilter;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.mock.http.server.reactive.MockServerHttpRequest;
import org.springframework.mock.web.server.MockServerWebExchange;
import reactor.core.publisher.Mono;

/**
 * The quota filter at a fixed instant, against the real Redis of the test context: 23:30 UTC on 15 September is
 * already 06:30 on the 16th in Vietnam, so that day's counter is the one that counts — the same boundary as
 * services/ai/tests/test_usage.py.
 */
class AiQuotaGatewayFilterFactoryIT extends GatewayTestBase {

	private static final Instant LATE_UTC = Instant.parse("2026-09-15T23:30:00Z");

	private static final long LIMIT = 10_000;

	@Autowired
	private ReactiveStringRedisTemplate redis;

	private void set(String key, long value) {
		redis.opsForValue().set(key, Long.toString(value), Duration.ofHours(1)).block();
	}

	private Outcome startJob(UUID user) {
		GatewayFilter filter = new AiQuotaGatewayFilterFactory(redis, LIMIT, Clock.fixed(LATE_UTC, ZoneOffset.UTC))
			.apply(new Object());
		MockServerWebExchange exchange = MockServerWebExchange.from(MockServerHttpRequest.post("/api/ai/jobs"));
		Principal principal = user::toString;
		AtomicBoolean forwarded = new AtomicBoolean();
		filter.filter(exchange.mutate().principal(Mono.just(principal)).build(), next -> {
			forwarded.set(true);
			return Mono.empty();
		}).block();
		return new Outcome(forwarded.get(), exchange);
	}

	@Test
	void yesterdaysVietnameseCounterNoLongerCounts() {
		UUID user = UUID.randomUUID();
		set("quota:tokens:" + user + ":20260915", LIMIT);

		assertThat(startJob(user).forwarded()).isTrue();
	}

	@Test
	void theVietnameseDayAt2330UtcIsTheNextOne() {
		UUID user = UUID.randomUUID();
		set("quota:tokens:" + user + ":20260916", LIMIT);

		Outcome outcome = startJob(user);

		assertThat(outcome.forwarded()).isFalse();
		assertThat(outcome.exchange().getResponse().getStatusCode().value()).isEqualTo(429);
		// 17.5 hours to 17:00 UTC on the 16th.
		assertThat(outcome.exchange().getResponse().getHeaders().getFirst("Retry-After")).isEqualTo("63000");
		assertThat(outcome.exchange().getResponse().getBodyAsString().block())
			.contains("\"resetsAt\":\"2026-09-17T00:00:00+07:00\"");
	}

	private record Outcome(boolean forwarded, MockServerWebExchange exchange) {
	}
}
