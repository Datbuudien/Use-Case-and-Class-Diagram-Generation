package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.InstanceOfAssertFactories.STRING;
import static org.assertj.core.api.Assertions.as;

import com.umlcollab.gateway.support.FakeDownstream.Received;
import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.TestDownstreams;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/**
 * The headers a service trusts must be written by the gateway and by nobody else. If any of these assertions ever
 * fail, one HTTP header is enough to act as another account.
 */
class HeaderSecurityApiIT extends GatewayTestBase {

	@Test
	void refusesAnIdentityTheClientInvented() {
		UUID realUser = UUID.randomUUID();
		UUID pretendUser = UUID.randomUUID();

		http.get("/api/projects", Map.of("Authorization", "Bearer " + auth.accessToken(realUser), "X-User-Id",
				pretendUser.toString(), "X-User-Roles", "ADMIN"));

		Received received = TestDownstreams.PROJECT.lastRequest();
		assertThat(received.header("X-User-Id")).contains(realUser.toString());
		assertThat(received.hasHeader("X-User-Roles")).isFalse();
	}

	@Test
	void neverPassesOnTheSecretOfTheInternalApis() {
		http.get("/api/projects",
				Map.of("Authorization", signedIn().get("Authorization"), "X-Internal-Token", "guessed-secret"));

		assertThat(TestDownstreams.PROJECT.lastRequest().hasHeader("X-Internal-Token")).isFalse();
	}

	/**
	 * The auth service counts failed logins per address. A client that could pick its own address would get a fresh
	 * budget for every attempt, which is the whole of the login throttle gone.
	 */
	@Test
	void doesNotLetAClientChooseItsOwnAddress() {
		http.post("/api/auth/login", Map.of("X-Forwarded-For", "10.0.0.9", "X-Real-IP", "10.0.0.9", "Forwarded",
				"for=10.0.0.9"));

		Received received = TestDownstreams.AUTH.lastRequest();
		assertThat(received.header("X-Forwarded-For")).as("the address the gateway itself saw")
				.isPresent()
				.get(as(STRING))
				.contains("127.0.0.1")
				.doesNotContain("10.0.0.9");
		assertThat(received.hasHeader("X-Real-IP")).isFalse();
		// The gateway writes a `Forwarded` header of its own once it knows which peers to trust; what matters is that
		// the address in it is the one the gateway saw, not the one the caller asked for.
		assertThat(received.header("Forwarded")).isPresent().get(as(STRING)).doesNotContain("10.0.0.9");
	}

	@Test
	void saysNothingAboutAUserWhenNobodyIsSignedIn() {
		http.post("/api/auth/login", Map.of("X-User-Id", UUID.randomUUID().toString()));

		assertThat(TestDownstreams.AUTH.lastRequest().hasHeader("X-User-Id")).isFalse();
	}
}
