package com.umlcollab.project.config;

import java.time.Duration;
import java.util.List;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/** Everything this service reads from the environment. */
@ConfigurationProperties(prefix = "app")
public record AppProperties(
		Jwt jwt,
		Auth auth,
		ShareLink shareLink,
		Events events,
		@DefaultValue("") String internalToken,
		@DefaultValue("http://localhost:5173") List<String> corsAllowedOrigins) {

	public record Jwt(String issuer, String audience) {
	}

	/** The auth service, which signs every JWT of the platform, including collaboration tokens. */
	public record Auth(String baseUrl, Duration timeout) {
	}

	public record ShareLink(@DefaultValue("7") int defaultDays, @DefaultValue("30") int maxDays) {
	}

	public record Events(@DefaultValue("uml.events") String exchange) {
	}
}
