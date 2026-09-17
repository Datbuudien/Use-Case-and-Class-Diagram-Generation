package com.umlcollab.auth.config;

import com.nimbusds.jose.JOSEException;
import com.nimbusds.jose.jwk.JWKSet;
import com.nimbusds.jose.jwk.RSAKey;
import com.nimbusds.jose.jwk.source.ImmutableJWKSet;
import com.umlcollab.auth.infra.security.PemKeys;
import java.io.IOException;
import java.nio.file.Path;
import java.security.GeneralSecurityException;
import java.util.List;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.security.oauth2.core.DelegatingOAuth2TokenValidator;
import org.springframework.security.oauth2.jwt.JwtClaimNames;
import org.springframework.security.oauth2.jwt.JwtClaimValidator;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtValidators;
import org.springframework.security.oauth2.jwt.NimbusJwtDecoder;
import org.springframework.security.oauth2.jwt.NimbusJwtEncoder;

/**
 * The signing key of the whole platform: this service is the only issuer, every other service verifies through
 * /.well-known/jwks.json. The key pair is mounted read-only and never part of the image.
 */
@Configuration(proxyBeanMethods = false)
class JwtKeysConfig {

	@Bean
	RSAKey rsaKey(AppProperties properties) throws IOException, GeneralSecurityException, JOSEException {
		AppProperties.Jwt jwt = properties.jwt();
		return new RSAKey.Builder(PemKeys.readPublic(Path.of(jwt.publicKeyPath())))
				.privateKey(PemKeys.readPrivate(Path.of(jwt.privateKeyPath())))
				.keyIDFromThumbprint()
				.build();
	}

	@Bean
	JwtEncoder jwtEncoder(RSAKey rsaKey) {
		return new NimbusJwtEncoder(new ImmutableJWKSet<>(new JWKSet(rsaKey)));
	}

	/** Access tokens of this platform: right issuer and audience uml-api (a collab token is not accepted here). */
	@Bean
	JwtDecoder jwtDecoder(RSAKey rsaKey, AppProperties properties) throws JOSEException {
		NimbusJwtDecoder decoder = NimbusJwtDecoder.withPublicKey(rsaKey.toRSAPublicKey()).build();
		decoder.setJwtValidator(new DelegatingOAuth2TokenValidator<>(
				JwtValidators.createDefaultWithIssuer(properties.jwt().issuer()),
				new JwtClaimValidator<List<String>>(
						JwtClaimNames.AUD,
						audience -> audience != null && audience.contains(properties.jwt().apiAudience()))));
		return decoder;
	}
}
