package com.umlcollab.auth.api;

import com.nimbusds.jose.JOSEException;
import com.nimbusds.jose.jwk.JWKSet;
import com.nimbusds.jose.jwk.RSAKey;
import com.nimbusds.jose.jwk.gen.RSAKeyGenerator;
import com.nimbusds.jose.jwk.source.ImmutableJWKSet;
import com.umlcollab.auth.domain.Role;
import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.config.AppProperties;
import com.umlcollab.auth.infra.security.TokenService;
import java.time.Clock;
import java.time.Instant;
import org.springframework.security.oauth2.jwt.NimbusJwtEncoder;

/** Tokens that look right but were not signed by this service. */
final class SignedJwtFixtures {

	private SignedJwtFixtures() {
	}

	static String signedWithAnotherKey(AppProperties properties) {
		try {
			RSAKey otherKey = new RSAKeyGenerator(2048).keyIDFromThumbprint(true).generate();
			TokenService foreignIssuer = new TokenService(
					new NimbusJwtEncoder(new ImmutableJWKSet<>(new JWKSet(otherKey))), properties,
					Clock.fixed(Instant.now(), java.time.ZoneOffset.UTC));
			UserAccount user = new UserAccount("outsider@uml.local", "hash", "Outsider", Role.ADMIN, Instant.now());
			return foreignIssuer.accessToken(user).value();
		}
		catch (JOSEException e) {
			throw new IllegalStateException(e);
		}
	}
}
