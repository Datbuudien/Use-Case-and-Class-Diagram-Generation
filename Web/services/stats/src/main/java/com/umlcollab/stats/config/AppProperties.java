package com.umlcollab.stats.config;

import java.time.Duration;
import java.time.ZoneId;
import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * @param zone the calendar day of the statistics, which is also the day of the token quota
 * @param internalToken shared secret of the internal service APIs (the project service's access check, the auth
 *     service's account directory)
 */
@ConfigurationProperties(prefix = "app")
public record AppProperties(ZoneId zone, Events events, StoreRetry storeRetry, Jwt jwt, Project project, Auth auth,
		String internalToken, Quota quota, Report report) {

	/** Where the events arrive, and where those that cannot be read end up. */
	public record Events(String exchange, String queue, String deadLetterExchange, String deadLetterQueue) {
	}

	public record StoreRetry(long maxRetries, Duration delay) {
	}

	/**
	 * @param issuer the auth service; a token signed by anybody else is refused
	 * @param audience tokens minted for the API. Collaboration tokens carry `uml-collab` and must not open the API
	 */
	public record Jwt(String issuer, String audience) {
	}

	public record Project(String baseUrl, Duration timeout) {
	}

	/** The auth service, which turns account ids into emails and back. */
	public record Auth(String baseUrl, Duration timeout) {
	}

	/** @param defaultDailyTokens the daily token limit of a user without a limit of their own */
	public record Quota(long defaultDailyTokens) {
	}

	/**
	 * @param maxDays the longest period, in calendar days, one report may cover
	 * @param topUsers how many users the admin overview ranks
	 */
	public record Report(int maxDays, int topUsers) {
	}
}
