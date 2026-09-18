package com.umlcollab.project.support;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.TestcontainersConfiguration;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.TestPropertySource;

/**
 * A running service on a random port, backed by Postgres and RabbitMQ containers and by the fake auth and
 * collaboration services.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Import(TestcontainersConfiguration.class)
@TestPropertySource(properties = { "app.internal-token=" + FakeAuthServer.INTERNAL_TOKEN,
		"app.cors-allowed-origins=http://localhost:5173" })
public abstract class ApiTestBase {

	protected final FakeAuthServer auth = FakeAuthServer.instance();

	protected final FakeCollabServer collab = FakeCollabServer.instance();

	@LocalServerPort
	protected int port;

	protected HttpTestClient http;

	@DynamicPropertySource
	static void services(DynamicPropertyRegistry registry) {
		FakeAuthServer auth = FakeAuthServer.instance();
		registry.add("spring.security.oauth2.resourceserver.jwt.jwk-set-uri", auth::jwksUrl);
		registry.add("app.auth.base-url", auth::baseUrl);
		registry.add("app.collab.base-url", FakeCollabServer.instance()::baseUrl);
	}

	@BeforeEach
	void createClient() {
		http = new HttpTestClient(port);
		auth.reset();
		collab.reset();
	}

	protected TestUser newUser() {
		UUID id = UUID.randomUUID();
		return new TestUser(id, auth.accessToken(id));
	}

	protected UUID createProject(TestUser owner, String name) {
		Response response = http.postJson("/projects", Map.of("name", name), owner.headers());
		assertThat(response.status()).as("create project: %s", response.body()).isEqualTo(201);
		return UUID.fromString(response.text("id"));
	}

	/** Adds a member the way the product does it: the owner shares a link and the other account redeems it. */
	protected void addMember(TestUser owner, UUID projectId, TestUser member, String role) {
		Response created = http.postJson("/projects/" + projectId + "/share-links", Map.of("role", role),
				owner.headers());
		assertThat(created.status()).as("create share link: %s", created.body()).isEqualTo(201);
		Response redeemed = http.post("/share/" + created.text("token") + "/redeem", member.headers());
		assertThat(redeemed.status()).as("redeem share link: %s", redeemed.body()).isEqualTo(200);
		assertThat(redeemed.text("role")).isEqualTo(role);
	}

	protected record TestUser(UUID id, String accessToken) {

		public Map<String, String> headers() {
			return Map.of("Authorization", "Bearer " + accessToken);
		}
	}
}
