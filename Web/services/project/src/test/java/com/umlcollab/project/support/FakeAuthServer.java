package com.umlcollab.project.support;

import com.nimbusds.jose.JOSEException;
import com.nimbusds.jose.jwk.JWKSet;
import com.nimbusds.jose.jwk.RSAKey;
import com.nimbusds.jose.jwk.gen.RSAKeyGenerator;
import com.nimbusds.jose.jwk.source.ImmutableJWKSet;
import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import org.springframework.security.oauth2.jose.jws.SignatureAlgorithm;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.security.oauth2.jwt.NimbusJwtEncoder;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Stands in for the auth service: it publishes a key set, signs the access tokens the tests present, and mints
 * collaboration tokens. Using a real HTTP server rather than a mocked bean means the JWT decoder and the HTTP client
 * of this service are exercised exactly as they are in production, including the internal token header.
 */
public final class FakeAuthServer {

	public static final String ISSUER = "uml-auth";
	public static final String API_AUDIENCE = "uml-api";
	public static final String COLLAB_AUDIENCE = "uml-collab";
	public static final String INTERNAL_TOKEN = "internal-token-for-tests";
	public static final Duration COLLAB_TOKEN_TTL = Duration.ofMinutes(5);

	private static final JsonMapper JSON = JsonMapper.builder().build();
	private static final FakeAuthServer INSTANCE = new FakeAuthServer();

	private final HttpServer server;
	private final RSAKey key;
	private final JwtEncoder encoder;
	private final List<CollabTokenCall> collabCalls = new CopyOnWriteArrayList<>();

	private volatile boolean reachable = true;

	private FakeAuthServer() {
		try {
			this.key = new RSAKeyGenerator(2048).keyIDFromThumbprint(true).generate();
			this.encoder = new NimbusJwtEncoder(new ImmutableJWKSet<>(new JWKSet(this.key)));
			this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
		}
		catch (JOSEException e) {
			throw new IllegalStateException("could not generate the test key", e);
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
		server.createContext("/.well-known/jwks.json", this::jwks);
		server.createContext("/internal/tokens/collab", this::collabToken);
		server.createContext("/internal/users/lookup", this::lookup);
		server.start();
		Runtime.getRuntime().addShutdownHook(new Thread(() -> server.stop(0)));
	}

	public static FakeAuthServer instance() {
		return INSTANCE;
	}

	public String baseUrl() {
		return "http://127.0.0.1:" + server.getAddress().getPort();
	}

	public String jwksUrl() {
		return baseUrl() + "/.well-known/jwks.json";
	}

	/** The token a signed-in browser would send, signed by the same key the service reads from the key set. */
	public String accessToken(UUID userId) {
		return token(userId, API_AUDIENCE, Duration.ofMinutes(15));
	}

	/** A token of the platform that is not meant for this API, to prove the audience is really checked. */
	public String collabAudienceToken(UUID userId) {
		return token(userId, COLLAB_AUDIENCE, COLLAB_TOKEN_TTL);
	}

	public String expiredAccessToken(UUID userId) {
		Instant now = Instant.now();
		return token(userId, API_AUDIENCE, now.minus(Duration.ofMinutes(20)), now.minus(Duration.ofMinutes(5)));
	}

	public List<CollabTokenCall> collabCalls() {
		return Collections.unmodifiableList(collabCalls);
	}

	/** The email the fake directory gives an account: every id is an account here. */
	public static String emailOf(UUID userId) {
		return "user-" + userId + "@uml.test";
	}

	/** Makes the mint endpoint and the directory fail, the way an auth service that is down or overloaded would. */
	public void breakDown() {
		this.reachable = false;
	}

	public void reset() {
		collabCalls.clear();
		this.reachable = true;
	}

	private String token(UUID userId, String audience, Duration ttl) {
		Instant now = Instant.now();
		return token(userId, audience, now.minus(Duration.ofMinutes(1)), now.plus(ttl));
	}

	private String token(UUID userId, String audience, Instant issuedAt, Instant expiresAt) {
		JwtClaimsSet claims = JwtClaimsSet.builder()
				.issuer(ISSUER)
				.audience(List.of(audience))
				.subject(userId.toString())
				.issuedAt(issuedAt)
				.expiresAt(expiresAt)
				.id(UUID.randomUUID().toString())
				.claim("roles", List.of("USER"))
				.build();
		return encoder.encode(JwtEncoderParameters.from(JwsHeader.with(SignatureAlgorithm.RS256).build(), claims))
				.getTokenValue();
	}

	private void jwks(HttpExchange exchange) throws IOException {
		respond(exchange, 200, new JWKSet(key.toPublicJWK()).toString());
	}

	private void collabToken(HttpExchange exchange) throws IOException {
		String internalToken = exchange.getRequestHeaders().getFirst("X-Internal-Token");
		JsonNode body = JSON.readTree(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
		collabCalls.add(new CollabTokenCall(internalToken, body.path("userId").asString(),
				body.path("projectId").asString(), body.path("role").asString()));
		if (!reachable) {
			respond(exchange, 503, "{\"detail\":\"down\"}");
			return;
		}
		if (!INTERNAL_TOKEN.equals(internalToken)) {
			respond(exchange, 401, "{\"detail\":\"unauthorized\"}");
			return;
		}
		String token = token(UUID.fromString(body.path("userId").asString()), COLLAB_AUDIENCE, COLLAB_TOKEN_TTL);
		respond(exchange, 200,
				"{\"token\":\"%s\",\"expiresIn\":%d}".formatted(token, COLLAB_TOKEN_TTL.toSeconds()));
	}

	private void lookup(HttpExchange exchange) throws IOException {
		if (!reachable) {
			respond(exchange, 503, "{\"detail\":\"down\"}");
			return;
		}
		if (!INTERNAL_TOKEN.equals(exchange.getRequestHeaders().getFirst("X-Internal-Token"))) {
			respond(exchange, 401, "{\"detail\":\"unauthorized\"}");
			return;
		}
		JsonNode body = JSON.readTree(new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8));
		List<Map<String, String>> accounts = body.path("ids")
			.valueStream()
			.map(id -> Map.of("id", id.asString(), "email", emailOf(UUID.fromString(id.asString())),
					"displayName", "Người dùng"))
			.toList();
		respond(exchange, 200, JSON.writeValueAsString(accounts));
	}

	private static void respond(HttpExchange exchange, int status, String body) throws IOException {
		byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
		exchange.getResponseHeaders().add("Content-Type", "application/json");
		exchange.sendResponseHeaders(status, bytes.length);
		exchange.getResponseBody().write(bytes);
		exchange.close();
	}

	/** What the project service asked for, so a test can check the header and the role that were sent. */
	public record CollabTokenCall(String internalToken, String userId, String projectId, String role) {
	}
}
