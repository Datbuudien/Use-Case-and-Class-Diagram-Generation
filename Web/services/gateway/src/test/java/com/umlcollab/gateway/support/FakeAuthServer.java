package com.umlcollab.gateway.support;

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
import java.util.UUID;
import org.springframework.security.oauth2.jose.jws.SignatureAlgorithm;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.security.oauth2.jwt.NimbusJwtEncoder;

/**
 * Publishes a key set and signs the tokens the tests present, standing in for the auth service. Running a real HTTP
 * server rather than mocking the decoder means the gateway verifies signatures, issuer, audience and expiry exactly
 * as it does in production.
 */
public final class FakeAuthServer {

	public static final String ISSUER = "uml-auth";
	public static final String API_AUDIENCE = "uml-api";
	public static final String COLLAB_AUDIENCE = "uml-collab";

	private static final FakeAuthServer INSTANCE = new FakeAuthServer();

	private final HttpServer server;
	private final RSAKey key;
	private final JwtEncoder encoder;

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
		server.start();
		Runtime.getRuntime().addShutdownHook(new Thread(() -> server.stop(0)));
	}

	public static FakeAuthServer instance() {
		return INSTANCE;
	}

	public String jwksUrl() {
		return "http://127.0.0.1:" + server.getAddress().getPort() + "/.well-known/jwks.json";
	}

	/** The token a signed-in browser sends. */
	public String accessToken(UUID userId) {
		return token(userId, API_AUDIENCE, ISSUER, List.of("USER"), Duration.ofMinutes(15));
	}

	public String adminToken(UUID userId) {
		return token(userId, API_AUDIENCE, ISSUER, List.of("ADMIN"), Duration.ofMinutes(15));
	}

	/** Signed by the same key for the same platform, but meant for the WebSocket, not for this API. */
	public String collabToken(UUID userId) {
		return token(userId, COLLAB_AUDIENCE, ISSUER, List.of("USER"), Duration.ofMinutes(5));
	}

	public String tokenOfAnotherIssuer(UUID userId) {
		return token(userId, API_AUDIENCE, "somebody-else", List.of("USER"), Duration.ofMinutes(15));
	}

	public String expiredToken(UUID userId) {
		Instant now = Instant.now();
		return token(userId, API_AUDIENCE, ISSUER, List.of("USER"), now.minus(Duration.ofMinutes(20)),
				now.minus(Duration.ofMinutes(5)));
	}

	private String token(UUID userId, String audience, String issuer, List<String> roles, Duration ttl) {
		Instant now = Instant.now();
		return token(userId, audience, issuer, roles, now.minus(Duration.ofMinutes(1)), now.plus(ttl));
	}

	private String token(UUID userId, String audience, String issuer, List<String> roles, Instant issuedAt,
			Instant expiresAt) {
		JwtClaimsSet claims = JwtClaimsSet.builder()
				.issuer(issuer)
				.audience(List.of(audience))
				.subject(userId.toString())
				.issuedAt(issuedAt)
				.expiresAt(expiresAt)
				.id(UUID.randomUUID().toString())
				.claim("roles", roles)
				.build();
		return encoder.encode(JwtEncoderParameters.from(JwsHeader.with(SignatureAlgorithm.RS256).build(), claims))
				.getTokenValue();
	}

	private void jwks(HttpExchange exchange) throws IOException {
		byte[] body = new JWKSet(key.toPublicJWK()).toString().getBytes(StandardCharsets.UTF_8);
		exchange.getResponseHeaders().add("Content-Type", "application/json");
		exchange.sendResponseHeaders(200, body.length);
		exchange.getResponseBody().write(body);
		exchange.close();
	}
}
