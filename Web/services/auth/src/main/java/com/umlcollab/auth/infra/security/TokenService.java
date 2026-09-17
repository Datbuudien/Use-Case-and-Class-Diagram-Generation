package com.umlcollab.auth.infra.security;

import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.config.AppProperties;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import org.springframework.security.oauth2.jwt.JwsHeader;
import org.springframework.security.oauth2.jwt.JwtClaimsSet;
import org.springframework.security.oauth2.jwt.JwtEncoder;
import org.springframework.security.oauth2.jwt.JwtEncoderParameters;
import org.springframework.security.oauth2.jose.jws.SignatureAlgorithm;
import org.springframework.stereotype.Service;

/** Signs the two kinds of JWT of the platform. The audience is what keeps them apart. */
@Service
public class TokenService {

	private final JwtEncoder encoder;
	private final AppProperties properties;
	private final Clock clock;

	public TokenService(JwtEncoder encoder, AppProperties properties, Clock clock) {
		this.encoder = encoder;
		this.properties = properties;
		this.clock = clock;
	}

	public IssuedToken accessToken(UserAccount user) {
		Instant now = clock.instant();
		Duration ttl = properties.jwt().accessTtl();
		String token = encode(JwtClaimsSet.builder()
				.issuer(properties.jwt().issuer())
				.audience(List.of(properties.jwt().apiAudience()))
				.subject(user.id().toString())
				.issuedAt(now)
				.expiresAt(now.plus(ttl))
				.id(UUID.randomUUID().toString())
				.claim("email", user.email())
				.claim("roles", List.of(user.role().name()))
				.build());
		return new IssuedToken(token, ttl);
	}

	/** Only minted for the project service, which has already checked the role of the user on that project. */
	public IssuedToken collabToken(UUID userId, UUID projectId, String projectRole) {
		Instant now = clock.instant();
		Duration ttl = properties.jwt().collabTtl();
		String token = encode(JwtClaimsSet.builder()
				.issuer(properties.jwt().issuer())
				.audience(List.of(properties.jwt().collabAudience()))
				.subject(userId.toString())
				.issuedAt(now)
				.expiresAt(now.plus(ttl))
				.id(UUID.randomUUID().toString())
				.claim("pid", projectId.toString())
				.claim("role", projectRole.toLowerCase(Locale.ROOT))
				.build());
		return new IssuedToken(token, ttl);
	}

	private String encode(JwtClaimsSet claims) {
		JwsHeader header = JwsHeader.with(SignatureAlgorithm.RS256).build();
		return encoder.encode(JwtEncoderParameters.from(header, claims)).getTokenValue();
	}

	public record IssuedToken(String value, Duration ttl) {

		public long expiresInSeconds() {
			return ttl.toSeconds();
		}
	}
}
