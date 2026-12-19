package com.umlcollab.stats.support;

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
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import org.springframework.security.oauth2.jose.jws.SignatureAlgorithm;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.security.oauth2.jwt.NimbusJwtEncoder;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Publishes a key set and signs the tokens the tests present, standing in for the auth service. A real HTTP server
 * rather than a mocked decoder means signature, issuer, audience, expiry and roles are checked as in production.
 * It also answers the internal account directory for the accounts a test {@linkplain #account registers}.
 */
public final class FakeAuthServer {

	public static final String ISSUER = "uml-auth";
	public static final String API_AUDIENCE = "uml-api";
	public static final String COLLAB_AUDIENCE = "uml-collab";

	private static final FakeAuthServer INSTANCE = new FakeAuthServer();

	private final HttpServer server;
	private final RSAKey key;
	private final JwtEncoder encoder;
	private final Map<UUID, String> emails = new ConcurrentHashMap<>();
	private static final JsonMapper JSON = JsonMapper.builder().build();

	private volatile boolean directoryUp = true;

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
		server.createContext("/internal/users", this::everyone);
		server.createContext("/internal/users/lookup", this::lookup);
		server.createContext("/internal/users/by-email", this::byEmail);
		server.start();
		Runtime.getRuntime().addShutdownHook(new Thread(() -> server.stop(0)));
	}

	public static FakeAuthServer instance() {
		return INSTANCE;
	}

	public String jwksUrl() {
		return baseUrl() + "/.well-known/jwks.json";
	}

	public String baseUrl() {
		return "http://127.0.0.1:" + server.getAddress().getPort();
	}

	/** An account the directory knows; returns its id. Emails are unique per test, so accounts never clash. */
	public UUID account(String email) {
		UUID id = UUID.randomUUID();
		emails.put(id, email);
		return id;
	}

	/** Makes the directory fail, the way an auth service that is down would; {@link #restore} undoes it. */
	public void breakDirectory() {
		this.directoryUp = false;
	}

	public void restore() {
		this.directoryUp = true;
	}

	/** The token a signed-in browser sends. */
	public String accessToken(UUID userId) {
		return token(userId, API_AUDIENCE, List.of("USER"), Duration.ofMinutes(15));
	}

	public String adminToken(UUID userId) {
		return token(userId, API_AUDIENCE, List.of("ADMIN"), Duration.ofMinutes(15));
	}

	/** An administrator's token meant for the WebSocket, not for this API. */
	public String collabToken(UUID userId) {
		return token(userId, COLLAB_AUDIENCE, List.of("ADMIN"), Duration.ofMinutes(5));
	}

	private String token(UUID userId, String audience, List<String> roles, Duration ttl) {
		Instant now = Instant.now();
		JwtClaimsSet claims = JwtClaimsSet.builder()
				.issuer(ISSUER)
				.audience(List.of(audience))
				.subject(userId.toString())
				.issuedAt(now.minus(Duration.ofMinutes(1)))
				.expiresAt(now.plus(ttl))
				.id(UUID.randomUUID().toString())
				.claim("roles", roles)
				.build();
		return encoder.encode(JwtEncoderParameters.from(JwsHeader.with(SignatureAlgorithm.RS256).build(), claims))
				.getTokenValue();
	}

	private void jwks(HttpExchange exchange) throws IOException {
		respond(exchange, 200, new JWKSet(key.toPublicJWK()).toString());
	}

	private void everyone(HttpExchange exchange) throws IOException {
		if (!allowed(exchange)) {
			return;
		}
		List<Map<String, String>> all = emails.entrySet()
			.stream()
			.sorted(Map.Entry.comparingByValue())
			.map(entry -> Map.of("id", entry.getKey().toString(), "email", entry.getValue(), "displayName", "Người dùng"))
			.toList();
		respond(exchange, 200, JSON.writeValueAsString(all));
	}

	private void lookup(HttpExchange exchange) throws IOException {
		if (!allowed(exchange)) {
			return;
		}
		JsonNode body = JSON.readTree(exchange.getRequestBody().readAllBytes());
		List<Map<String, String>> found = body.path("ids")
			.valueStream()
			.map(id -> UUID.fromString(id.asString()))
			.filter(emails::containsKey)
			.map(id -> Map.of("id", id.toString(), "email", emails.get(id), "displayName", "Người dùng"))
			.toList();
		respond(exchange, 200, JSON.writeValueAsString(found));
	}

	private void byEmail(HttpExchange exchange) throws IOException {
		if (!allowed(exchange)) {
			return;
		}
		String email = JSON.readTree(exchange.getRequestBody().readAllBytes()).path("email").asString().toLowerCase();
		var found = emails.entrySet().stream().filter(entry -> entry.getValue().equals(email)).findFirst();
		if (found.isEmpty()) {
			respond(exchange, 404, "{\"type\":\"not-found\"}");
			return;
		}
		respond(exchange, 200, JSON.writeValueAsString(Map.of("id", found.get().getKey().toString(), "email",
				found.get().getValue(), "displayName", "Người dùng")));
	}

	/** The internal token of the tests, and a directory that is up; answers the refusal itself otherwise. */
	private boolean allowed(HttpExchange exchange) throws IOException {
		if (!directoryUp) {
			respond(exchange, 503, "{\"type\":\"down\"}");
			return false;
		}
		if (!FakeProjectServer.INTERNAL_TOKEN.equals(exchange.getRequestHeaders().getFirst("X-Internal-Token"))) {
			respond(exchange, 401, "{\"type\":\"unauthorized\"}");
			return false;
		}
		return true;
	}

	private static void respond(HttpExchange exchange, int status, String body) throws IOException {
		byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
		exchange.getResponseHeaders().add("Content-Type", "application/json");
		exchange.sendResponseHeaders(status, bytes.length);
		exchange.getResponseBody().write(bytes);
		exchange.close();
	}
}
