package com.umlcollab.stats.config;

import java.time.Duration;
import java.time.ZoneId;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties(prefix = "app")
public record AppProperties(ZoneId zone, Events events, StoreRetry storeRetry) {

	/** Where the events arrive, and where those that cannot be read end up. */
	public record Events(String exchange, String queue, String deadLetterExchange, String deadLetterQueue) {
	}

	public record StoreRetry(long maxRetries, Duration delay) {
	}
}
