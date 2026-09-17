package com.umlcollab.auth.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;

class AppPropertiesTest {

	@Test
	void normalizesAdminEmailsLikeStoredEmails() {
		AppProperties properties = properties(List.of(" Admin@UML.local ", "", "second@uml.local"));

		assertThat(properties.normalizedAdminEmails()).containsExactlyInAnyOrder("admin@uml.local",
				"second@uml.local");
	}

	@Test
	void acceptsAnEmptyAdminList() {
		assertThat(properties(List.of("")).normalizedAdminEmails()).isEmpty();
	}

	private static AppProperties properties(List<String> adminEmails) {
		return new AppProperties(
				new AppProperties.Jwt("uml-auth", "uml-api", "uml-collab", "private.pem", "public.pem",
						Duration.ofMinutes(15), Duration.ofMinutes(5)),
				new AppProperties.Refresh(Duration.ofDays(7), "/api/auth", false),
				new AppProperties.Login(5, Duration.ofMinutes(15)), adminEmails, "internal", List.of());
	}
}
