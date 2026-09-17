package com.umlcollab.auth.support;

import com.umlcollab.auth.TestKeys;
import com.umlcollab.auth.TestcontainersConfiguration;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.TestPropertySource;

/** A running service on a random port, backed by Postgres and Redis containers. */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Import(TestcontainersConfiguration.class)
@TestPropertySource(properties = {
		"app.internal-token=" + ApiTestBase.INTERNAL_TOKEN,
		"app.admin-emails=admin@uml.local",
		"app.cors-allowed-origins=http://localhost:5173" })
public abstract class ApiTestBase {

	public static final String INTERNAL_TOKEN = "internal-token-for-tests";

	@LocalServerPort
	protected int port;

	@Autowired
	protected StringRedisTemplate redis;

	protected HttpTestClient http;

	@DynamicPropertySource
	static void keys(DynamicPropertyRegistry registry) {
		TestKeys.register(registry);
	}

	@BeforeEach
	void createClient() {
		http = new HttpTestClient(port);
		// Each test starts with empty sessions and login counters.
		redis.getConnectionFactory().getConnection().serverCommands().flushAll();
	}

	protected String uniqueEmail(String prefix) {
		return prefix + "+" + System.nanoTime() + "@uml.local";
	}
}
