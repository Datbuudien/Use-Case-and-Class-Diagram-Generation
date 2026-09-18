package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.TestcontainersConfiguration;
import com.umlcollab.gateway.support.FakeAuthServer;
import com.umlcollab.gateway.support.HttpTestClient;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import com.umlcollab.gateway.support.TestDownstreams;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.IntStream;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/**
 * Runs with deliberately tiny budgets: on the login route, which is the one a password guesser would hammer and is
 * counted per address, and on the project route, which is counted per account.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Import(TestcontainersConfiguration.class)
class RateLimitApiIT {

	private static final int BURST = 3;
	private static final int PROJECT_BURST = 4;

	@LocalServerPort
	private int port;

	private HttpTestClient http;

	@DynamicPropertySource
	static void tinyBudgetForLogin(DynamicPropertyRegistry registry) {
		TestDownstreams.registerUrls(registry);
		registry.add("RATE_AUTH_PER_SECOND", () -> 1);
		registry.add("RATE_AUTH_BURST", () -> BURST);
		registry.add("RATE_PROJECT_PER_SECOND", () -> 1);
		registry.add("RATE_PROJECT_BURST", () -> PROJECT_BURST);
		for (String route : List.of("AI", "STATS")) {
			registry.add("RATE_" + route + "_PER_SECOND", () -> 1000);
			registry.add("RATE_" + route + "_BURST", () -> 2000);
		}
	}

	@BeforeEach
	void prepare() {
		http = new HttpTestClient(port);
		TestDownstreams.resetAll();
	}

	@Test
	void stopsAFloodOfLoginAttemptsAndSaysWhenToComeBack() {
		List<Response> answers = IntStream.range(0, BURST * 4)
				.mapToObj(attempt -> http.post("/api/auth/login", Map.of()))
				.toList();

		List<Response> refused = answers.stream().filter(response -> response.status() == 429).toList();
		assertThat(refused).as("a burst of %d attempts should not all get through", answers.size()).isNotEmpty();
		assertThat(answers.getFirst().status()).as("the first attempt is a normal one").isEqualTo(200);

		Response first = refused.getFirst();
		assertThat(first.problemCode()).isEqualTo("rate-limited");
		assertThat(first.header("Retry-After")).isPresent();
		assertThat(TestDownstreams.AUTH.received()).as("refused attempts never reach the auth service")
				.hasSizeLessThan(answers.size());
	}

	/**
	 * Signed-in callers are counted one by one. Were the key the same for everybody, one busy account would use up
	 * the budget of the whole platform — an outage rather than a limit.
	 */
	@Test
	void spendsTheBudgetOfOneAccountWithoutTouchingAnother() {
		Map<String, String> busy = bearer(FakeAuthServer.instance().accessToken(UUID.randomUUID()));
		Map<String, String> quiet = bearer(FakeAuthServer.instance().accessToken(UUID.randomUUID()));

		List<Integer> spent = IntStream.range(0, PROJECT_BURST * 4)
				.mapToObj(attempt -> http.get("/api/projects", busy).status())
				.toList();

		assertThat(spent).as("the busy account runs out").contains(429);
		assertThat(http.get("/api/projects", quiet).status()).as("the other account is unaffected").isEqualTo(200);
	}

	private static Map<String, String> bearer(String token) {
		return Map.of("Authorization", "Bearer " + token);
	}
}
