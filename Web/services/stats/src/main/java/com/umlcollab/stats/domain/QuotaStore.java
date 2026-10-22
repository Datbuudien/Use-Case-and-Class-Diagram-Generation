package com.umlcollab.stats.domain;

import java.time.Instant;
import java.util.Map;
import java.util.OptionalLong;
import java.util.UUID;

/**
 * The daily AI token quota as Redis holds it. The AI service counts the tokens; the limit of a user is the default
 * unless an administrator set one here. Every method throws
 * {@link StatsExceptions.DependencyUnavailableException} when the store cannot be reached.
 */
public interface QuotaStore {

	/** Tokens the user has used on the day {@code now} falls on. */
	long usedOn(UUID userId, Instant now);

	/** The user's own limit, if an administrator set one that can be read as a number. */
	OptionalLong limitOf(UUID userId);

	void setLimit(UUID userId, long dailyTokens);

	/** @return false when the user had no limit of their own */
	boolean clearLimit(UUID userId);

	/** Every user with a limit of their own, at most {@code max} of them. */
	Map<UUID, Long> limits(int max);
}
