package com.umlcollab.gateway.support;

import com.umlcollab.gateway.TestcontainersConfiguration;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/** A running gateway on a random port, with a Redis container and recording services behind it. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Import(TestcontainersConfiguration.class)
public abstract class GatewayTestBase {

	protected final FakeAuthServer auth = FakeAuthServer.instance();

	@LocalServerPort
	protected int port;

	protected HttpTestClient http;

	@DynamicPropertySource
	static void gateway(DynamicPropertyRegistry registry) {
		TestDownstreams.registerUrls(registry);
		TestDownstreams.registerGenerousRateLimits(registry);
	}

	@BeforeEach
	void prepare() {
		http = new HttpTestClient(port);
		TestDownstreams.resetAll();
	}

	protected Map<String, String> signedIn() {
		return bearer(auth.accessToken(UUID.randomUUID()));
	}

	protected static Map<String, String> bearer(String token) {
		return Map.of("Authorization", "Bearer " + token);
	}
}
