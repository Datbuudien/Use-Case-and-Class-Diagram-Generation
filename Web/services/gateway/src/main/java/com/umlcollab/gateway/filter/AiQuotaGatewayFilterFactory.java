package com.umlcollab.gateway.filter;

import com.umlcollab.gateway.error.Problems;
import com.umlcollab.gateway.quota.AiQuotaKeys;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.cloud.gateway.filter.GatewayFilter;
import org.springframework.cloud.gateway.filter.factory.AbstractGatewayFilterFactory;
import org.springframework.data.redis.core.ReactiveStringRedisTemplate;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

/**
 * Refuses a new AI job at the edge once the caller's daily token quota is used up, so a user who is out of quota
 * never reaches the AI service. Only {@code POST /api/ai/jobs} is gated: reading jobs, following their progress and
 * exporting PlantUML cost no tokens. The AI service checks the same counter again before every model call, which
 * also covers a job that runs out half way. Used in application.yml as {@code AiQuota}.
 *
 * <p>The refusal is the AI service's own quota-exceeded problem ({@code used}, {@code limit}, {@code resetsAt},
 * {@code Retry-After}), so the web app cannot tell which of the two said no. A value in Redis that is not a number
 * counts as absent, as in the AI service and the stats service.
 *
 * <p>Redis unreachable: the request goes through and an error is logged — the same choice as the AI service, made
 * for the availability of the AI flow.
 */
@Component
public class AiQuotaGatewayFilterFactory extends AbstractGatewayFilterFactory<Object> {

	private static final Logger log = LoggerFactory.getLogger(AiQuotaGatewayFilterFactory.class);

	private final ReactiveStringRedisTemplate redis;
	private final long defaultLimit;
	private final Clock clock;

	@Autowired
	AiQuotaGatewayFilterFactory(ReactiveStringRedisTemplate redis,
			@Value("${AI_DAILY_TOKEN_QUOTA:200000}") long defaultLimit) {
		this(redis, defaultLimit, Clock.systemUTC());
	}

	AiQuotaGatewayFilterFactory(ReactiveStringRedisTemplate redis, long defaultLimit, Clock clock) {
		super(Object.class);
		this.redis = redis;
		this.defaultLimit = defaultLimit;
		this.clock = clock;
	}

	@Override
	public GatewayFilter apply(Object config) {
		return (exchange, chain) -> {
			if (!startsAJob(exchange)) {
				return chain.filter(exchange);
			}
			Instant now = clock.instant();
			return exchange.getPrincipal()
					.flatMap(principal -> usage(principal.getName(), now))
					.filter(Usage::exhausted)
					.map(Optional::of)
					.defaultIfEmpty(Optional.empty())
					.flatMap(spent -> spent.isPresent() ? refuse(exchange, spent.get(), now) : chain.filter(exchange));
		};
	}

	private static boolean startsAJob(ServerWebExchange exchange) {
		String path = exchange.getRequest().getPath().value();
		return exchange.getRequest().getMethod() == HttpMethod.POST
				&& (path.equals("/api/ai/jobs") || path.equals("/api/ai/jobs/"));
	}

	/** Empty when Redis cannot be read. */
	private Mono<Usage> usage(String userId, Instant now) {
		return redis.opsForValue()
				.multiGet(List.of(AiQuotaKeys.tokens(userId, now), AiQuotaKeys.limit(userId)))
				.map(values -> new Usage(number(values.get(0), 0), number(values.get(1), defaultLimit)))
				.onErrorResume(error -> {
					log.error("AI quota cannot be read, letting the request through: {}", error.getClass().getSimpleName());
					return Mono.empty();
				});
	}

	private static long number(String value, long fallback) {
		if (value == null) {
			return fallback;
		}
		try {
			return Long.parseLong(value);
		}
		catch (NumberFormatException e) {
			return fallback;
		}
	}

	private Mono<Void> refuse(ServerWebExchange exchange, Usage usage, Instant now) {
		long seconds = Math.max(1, Duration.between(now, AiQuotaKeys.resetsAt(now)).toSeconds());
		exchange.getResponse().getHeaders().set(HttpHeaders.RETRY_AFTER, Long.toString(seconds));
		Map<String, Object> extensions = new LinkedHashMap<>();
		extensions.put("used", usage.used());
		extensions.put("limit", usage.limit());
		extensions.put("resetsAt", AiQuotaKeys.resetsAtText(now));
		return Problems.write(exchange, HttpStatus.TOO_MANY_REQUESTS, "quota-exceeded",
				"The daily AI token quota is used up; it resets at midnight", extensions);
	}

	private record Usage(long used, long limit) {

		boolean exhausted() {
			return used >= limit;
		}
	}
}
