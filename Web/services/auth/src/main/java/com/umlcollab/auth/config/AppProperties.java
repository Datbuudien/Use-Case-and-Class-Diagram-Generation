package com.umlcollab.auth.config;

import com.umlcollab.auth.domain.UserAccount;
import java.time.Duration;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.boot.context.properties.bind.DefaultValue;

/** Everything this service reads from the environment. */
@ConfigurationProperties(prefix = "app")
public record AppProperties(
		Jwt jwt,
		Refresh refresh,
		Login login,
		@DefaultValue("") List<String> adminEmails,
		@DefaultValue("") String internalToken,
		@DefaultValue("http://localhost:5173") List<String> corsAllowedOrigins) {

	public record Jwt(
			String issuer,
			String apiAudience,
			String collabAudience,
			String privateKeyPath,
			String publicKeyPath,
			Duration accessTtl,
			Duration collabTtl) {
	}

	public record Refresh(Duration ttl, String cookiePath, boolean secureCookie) {
	}

	public record Login(int maxFailures, Duration failureWindow) {
	}

	/** Admin emails, normalized like stored emails so they can be compared directly. */
	public Set<String> normalizedAdminEmails() {
		return adminEmails.stream()
				.filter(email -> !email.isBlank())
				.map(UserAccount::normalizeEmail)
				.collect(Collectors.toUnmodifiableSet());
	}
}
