package com.umlcollab.stats.infra.redis;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.UUID;

/**
 * The Redis keys of the daily AI token quota, shared with the AI service (which writes the counter) and the gateway
 * (which reads counter and limit). All three must agree on the key and on the day; QuotaKeysTest checks the same
 * vector as the gateway's AiQuotaKeysTest and services/ai's tests/test_usage.py.
 */
public final class QuotaKeys {

	static final String LIMIT_PREFIX = "quota:limit:";

	private QuotaKeys() {
	}

	/** Tokens used on the day of {@code now} in {@code zone}: {@code quota:tokens:{userId}:{yyyyMMdd}}. */
	public static String tokens(UUID userId, Instant now, ZoneId zone) {
		return tokens(userId.toString(), now, zone);
	}

	static String tokens(String userId, Instant now, ZoneId zone) {
		return "quota:tokens:" + userId + ":" + LocalDate.ofInstant(now, zone).format(DateTimeFormatter.BASIC_ISO_DATE);
	}

	/** A per-user daily limit set by an administrator, overriding the default. It never expires. */
	public static String limit(UUID userId) {
		return LIMIT_PREFIX + userId;
	}
}
