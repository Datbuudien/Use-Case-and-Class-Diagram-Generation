package com.umlcollab.auth.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.nimbusds.jwt.SignedJWT;
import com.umlcollab.auth.domain.Role;
import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.config.AppProperties;
import com.umlcollab.auth.infra.security.TokenService;
import com.umlcollab.auth.support.ApiTestBase;
import com.umlcollab.auth.support.HttpTestClient.Response;
import java.text.ParseException;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.time.ZoneOffset;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtException;
import org.springframework.security.oauth2.jwt.NimbusJwtDecoder;

/** Signing, publishing and accepting tokens: the contract every other service depends on. */
class TokenApiIT extends ApiTestBase {

	@Autowired
	private JwtEncoder jwtEncoder;

	@Autowired
	private AppProperties properties;

	@Autowired
	private TokenService tokenService;

	@Test
	void publishesTheSigningKeyAndAcceptsItsOwnTokens() throws ParseException {
		Response jwks = http.get("/.well-known/jwks.json");
		assertThat(jwks.status()).isEqualTo(200);
		assertThat(jwks.json().path("keys").get(0).path("kid").asString()).isNotBlank();
		// A private key must never leave the service.
		assertThat(jwks.body()).doesNotContain("\"d\"").doesNotContain("\"p\"");

		String accessToken = loginOf(uniqueEmail("member"));
		String keyId = SignedJWT.parse(accessToken).getHeader().getKeyID();
		assertThat(keyId).isEqualTo(jwks.json().path("keys").get(0).path("kid").asString());

		// Exactly what the gateway and the collaboration service do.
		Jwt decoded = NimbusJwtDecoder.withJwkSetUri("http://localhost:" + port + "/.well-known/jwks.json")
				.build()
				.decode(accessToken);
		assertThat(decoded.getAudience()).containsExactly("uml-api");
		// The issuer of this platform is a plain name, not a URL (Jwt#getIssuer would insist on a URL).
		assertThat(decoded.getClaimAsString("iss")).isEqualTo(properties.jwt().issuer());
		assertThat(decoded.getClaimAsStringList("roles")).containsExactly("USER");
	}

	@Test
	void mintsACollabTokenForTheProjectService() throws ParseException {
		UUID userId = UUID.randomUUID();
		UUID projectId = UUID.randomUUID();

		Response response = http.postJson("/internal/tokens/collab",
				Map.of("userId", userId.toString(), "projectId", projectId.toString(), "role", "editor"),
				Map.of("X-Internal-Token", INTERNAL_TOKEN));

		assertThat(response.status()).isEqualTo(200);
		assertThat(response.json().path("expiresIn").asLong()).isEqualTo(300);
		SignedJWT token = SignedJWT.parse(response.text("token"));
		assertThat(token.getJWTClaimsSet().getAudience()).containsExactly("uml-collab");
		assertThat(token.getJWTClaimsSet().getSubject()).isEqualTo(userId.toString());
		assertThat(token.getJWTClaimsSet().getStringClaim("pid")).isEqualTo(projectId.toString());
		assertThat(token.getJWTClaimsSet().getStringClaim("role")).isEqualTo("editor");
		assertThat(Duration.between(Instant.now(), token.getJWTClaimsSet().getExpirationTime().toInstant()))
				.isLessThanOrEqualTo(Duration.ofMinutes(5));
	}

	@Test
	void refusesInternalCallsWithoutTheSharedSecret() {
		Map<String, String> body = Map.of("userId", UUID.randomUUID().toString(), "projectId",
				UUID.randomUUID().toString(), "role", "viewer");

		assertThat(http.postJson("/internal/tokens/collab", body).status()).isEqualTo(401);
		assertThat(http.postJson("/internal/tokens/collab", body, Map.of("X-Internal-Token", "wrong")).status())
				.isEqualTo(401);
	}

	@Test
	void refusesAnUnknownProjectRole() {
		Response response = http.postJson("/internal/tokens/collab",
				Map.of("userId", UUID.randomUUID().toString(), "projectId", UUID.randomUUID().toString(), "role",
						"admin"),
				Map.of("X-Internal-Token", INTERNAL_TOKEN));

		assertThat(response.status()).isEqualTo(400);
		assertThat(response.problemCode()).isEqualTo("validation");
	}

	@Test
	void doesNotAcceptACollabTokenOnTheApi() {
		String collabToken = tokenService.collabToken(UUID.randomUUID(), UUID.randomUUID(), "editor").value();

		Response response = http.get("/auth/me", Map.of("Authorization", "Bearer " + collabToken));

		assertThat(response.status()).isEqualTo(401);
	}

	@Test
	void doesNotAcceptAnExpiredAccessToken() {
		Clock lastYear = Clock.fixed(Instant.now().minus(Duration.ofDays(365)), ZoneOffset.UTC);
		TokenService pastIssuer = new TokenService(jwtEncoder, properties, lastYear);
		UserAccount user = new UserAccount(uniqueEmail("old"), "hash", "Old Session", Role.USER, lastYear.instant());

		Response response = http.get("/auth/me",
				Map.of("Authorization", "Bearer " + pastIssuer.accessToken(user).value()));

		assertThat(response.status()).isEqualTo(401);
	}

	@Test
	void doesNotAcceptATokenSignedByAnotherIssuer() {
		String foreignToken = SignedJwtFixtures.signedWithAnotherKey(properties);

		assertThatThrownBy(() -> NimbusJwtDecoder
				.withJwkSetUri("http://localhost:" + port + "/.well-known/jwks.json")
				.build()
				.decode(foreignToken)).isInstanceOf(JwtException.class);
		assertThat(http.get("/auth/me", Map.of("Authorization", "Bearer " + foreignToken)).status()).isEqualTo(401);
	}

	private String loginOf(String email) {
		http.postJson("/auth/register",
				Map.of("email", email, "password", "correct horse battery", "displayName", "Token Tester"));
		return http.postJson("/auth/login", Map.of("email", email, "password", "correct horse battery"))
				.text("accessToken");
	}
}
