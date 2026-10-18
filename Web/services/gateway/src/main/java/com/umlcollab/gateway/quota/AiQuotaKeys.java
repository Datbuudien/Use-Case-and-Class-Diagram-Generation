package com.umlcollab.gateway.quota;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;

/**
 * The Redis keys of the daily AI token quota. The AI service writes the counter after every model call that was not
 * answered from cache; this gateway only reads it. Both must agree on the key and on the day it belongs to, which is
 * the Vietnamese calendar day — services/ai/app/usage/quota.py tests the same vector as {@code AiQuotaKeysTest}.
 */
public final class AiQuotaKeys {

	public static final ZoneId ZONE = ZoneId.of("Asia/Ho_Chi_Minh");

	private AiQuotaKeys() {
	}

	/** Tokens used today: {@code quota:tokens:{userId}:{yyyyMMdd}}. */
	public static String tokens(String userId, Instant now) {
		return "quota:tokens:" + userId + ":" + LocalDate.ofInstant(now, ZONE).format(DateTimeFormatter.BASIC_ISO_DATE);
	}

	/** A per-user daily limit set by an administrator, overriding the default. */
	public static String limit(String userId) {
		return "quota:limit:" + userId;
	}

	/** When today's counter stops counting: the next midnight in Vietnam. */
	public static Instant resetsAt(Instant now) {
		return LocalDate.ofInstant(now, ZONE).plusDays(1).atStartOfDay(ZONE).toInstant();
	}
}
