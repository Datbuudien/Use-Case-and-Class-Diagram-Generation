package com.umlcollab.auth.infra.redis;

import com.umlcollab.auth.domain.AuthExceptions.InvalidRefreshTokenException;
import com.umlcollab.auth.config.AppProperties;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.security.SecureRandom;
import java.time.Duration;
import java.util.Base64;
import java.util.HexFormat;
import java.util.Optional;
import java.util.Set;
import java.util.UUID;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

/**
 * Opaque refresh tokens. Redis only ever holds their SHA-256, and a token is valid exactly once: refreshing rotates
 * it. Presenting a token that was already rotated means it leaked, so the whole family (that login session) is
 * revoked.
 */
@Service
public class RefreshTokenService {

	private static final String TOKEN_KEY = "refresh:";
	private static final String FAMILY_KEY = "refresh-family:";
	private static final String USED_KEY = "refresh-used:";

	private final StringRedisTemplate redis;
	private final Duration ttl;
	private final SecureRandom random = new SecureRandom();

	RefreshTokenService(StringRedisTemplate redis, AppProperties properties) {
		this.redis = redis;
		this.ttl = properties.refresh().ttl();
	}

	/** A fresh login starts a new family. */
	public IssuedRefreshToken issue(UUID userId) {
		return issue(userId, UUID.randomUUID());
	}

	private IssuedRefreshToken issue(UUID userId, UUID familyId) {
		byte[] raw = new byte[32];
		random.nextBytes(raw);
		String token = Base64.getUrlEncoder().withoutPadding().encodeToString(raw);
		String hash = sha256(token);
		redis.opsForValue().set(TOKEN_KEY + hash, userId + ":" + familyId, ttl);
		redis.opsForSet().add(FAMILY_KEY + familyId, hash);
		redis.expire(FAMILY_KEY + familyId, ttl);
		return new IssuedRefreshToken(token, familyId, ttl);
	}

	public RotatedRefreshToken rotate(String token) {
		String hash = sha256(token);
		String owner = redis.opsForValue().getAndDelete(TOKEN_KEY + hash);
		if (owner == null) {
			// Already used (or never existed): if we know its family, the leak costs the attacker the whole session.
			Optional.ofNullable(redis.opsForValue().get(USED_KEY + hash))
					.map(UUID::fromString)
					.ifPresent(this::revokeFamily);
			throw new InvalidRefreshTokenException();
		}
		Owner parsed = Owner.parse(owner);
		redis.opsForValue().set(USED_KEY + hash, parsed.familyId().toString(), ttl);
		return new RotatedRefreshToken(parsed.userId(), issue(parsed.userId(), parsed.familyId()));
	}

	/** Logout: the presented token and every other token of the same login session stop working. */
	public void revoke(String token) {
		String hash = sha256(token);
		String owner = redis.opsForValue().get(TOKEN_KEY + hash);
		if (owner != null) {
			revokeFamily(Owner.parse(owner).familyId());
		}
	}

	private void revokeFamily(UUID familyId) {
		Set<String> hashes = redis.opsForSet().members(FAMILY_KEY + familyId);
		if (hashes != null && !hashes.isEmpty()) {
			redis.delete(hashes.stream().map(hash -> TOKEN_KEY + hash).toList());
		}
		redis.delete(FAMILY_KEY + familyId);
	}

	private static String sha256(String value) {
		try {
			return HexFormat.of()
					.formatHex(MessageDigest.getInstance("SHA-256").digest(value.getBytes(StandardCharsets.UTF_8)));
		}
		catch (NoSuchAlgorithmException e) {
			throw new IllegalStateException("SHA-256 is always available", e);
		}
	}

	private record Owner(UUID userId, UUID familyId) {

		static Owner parse(String value) {
			String[] parts = value.split(":", 2);
			return new Owner(UUID.fromString(parts[0]), UUID.fromString(parts[1]));
		}
	}

	public record IssuedRefreshToken(String value, UUID familyId, Duration ttl) {
	}

	public record RotatedRefreshToken(UUID userId, IssuedRefreshToken refreshToken) {
	}
}
