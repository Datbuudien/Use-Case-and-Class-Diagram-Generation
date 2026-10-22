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

	private static final DateTimeFormatter RESETS_AT = DateTimeFormatter.ofPattern("uuuu-MM-dd'T'HH:mm:ssXXX");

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

	/**
	 * {@link #resetsAt} as the AI service writes it in its quota-exceeded problem, e.g.
	 * {@code 2026-09-17T00:00:00+07:00}: local time with its offset, seconds always present.
	 */
	public static String resetsAtText(Instant now) {
		return RESETS_AT.format(resetsAt(now).atZone(ZONE));
	}
}
