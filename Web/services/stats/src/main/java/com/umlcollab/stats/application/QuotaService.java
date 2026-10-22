package com.umlcollab.stats.application;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.QuotaStore;
import java.time.Clock;
import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.Map;
import java.util.OptionalLong;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Service;

/**
 * The daily AI token quota as users and administrators see it. The AI service counts the tokens and refuses a model
 * call once the limit is reached; the gateway refuses a new job. This service only reads the counter, and is where
 * an administrator gives one user a limit other than the default ({@code quota:limit:{userId}}, without expiry).
 */
@Service
public class QuotaService {

	/** Plenty for anything a person can do in a day; a larger number is a typo, not a decision. */
	public static final long MAX_DAILY_TOKENS = 1_000_000_000L;

	/** How many per-user limits one listing returns. */
	static final int MAX_LISTED_LIMITS = 1000;

	private static final Logger log = LoggerFactory.getLogger(QuotaService.class);

	private final QuotaStore store;
	private final Clock clock;
	private final ZoneId zone;
	private final long defaultLimit;

	QuotaService(QuotaStore store, Clock clock, AppProperties properties) {
		this.store = store;
		this.clock = clock;
		this.zone = properties.zone();
		this.defaultLimit = properties.quota().defaultDailyTokens();
	}

	public QuotaStatus status(UUID userId) {
		Instant now = clock.instant();
		long used = store.usedOn(userId, now);
		OptionalLong own = store.limitOf(userId);
		long limit = own.orElse(defaultLimit);
		return new QuotaStatus(userId, used, limit, Math.max(0, limit - used), defaultLimit, own.isPresent(),
				resetsAt(now));
	}

	/**
	 * Takes effect on the next job: the gateway and the AI service read the limit on every request. 0 stops the user
	 * from starting any AI job.
	 */
	public QuotaStatus setLimit(UUID adminId, UUID userId, long dailyTokens) {
		store.setLimit(userId, dailyTokens);
		log.info("Daily AI token limit of user {} set to {} by admin {}", userId, dailyTokens, adminId);
		return status(userId);
	}

	/** Back to the default limit. */
	public QuotaStatus clearLimit(UUID adminId, UUID userId) {
		if (store.clearLimit(userId)) {
			log.info("Daily AI token limit of user {} reset to the default by admin {}", userId, adminId);
		}
		return status(userId);
	}

	public Limits limits() {
		return new Limits(defaultLimit, store.limits(MAX_LISTED_LIMITS));
	}

	/** Today's counter stops counting at the next midnight in the zone of the quota. */
	private Instant resetsAt(Instant now) {
		return LocalDate.ofInstant(now, zone).plusDays(1).atStartOfDay(zone).toInstant();
	}

	/**
	 * @param remaining tokens left today; a running job may still overshoot the limit by one model call
	 * @param overridden the limit was set by an administrator for this user
	 */
	public record QuotaStatus(UUID userId, long used, long limit, long remaining, long defaultLimit,
			boolean overridden, Instant resetsAt) {
	}

	/** @param overrides the users with a limit of their own, by user id */
	public record Limits(long defaultLimit, Map<UUID, Long> overrides) {
	}
}
