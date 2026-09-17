package com.umlcollab.auth.application;

import com.umlcollab.auth.domain.AuthExceptions.EmailTakenException;
import com.umlcollab.auth.domain.AuthExceptions.InvalidCredentialsException;
import com.umlcollab.auth.domain.AuthExceptions.UserNotFoundException;
import com.umlcollab.auth.domain.Role;
import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.domain.UserRepository;
import com.umlcollab.auth.config.AppProperties;
import com.umlcollab.auth.infra.redis.LoginThrottle;
import java.time.Clock;
import java.util.UUID;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
public class AuthService {

	private final UserRepository users;
	private final PasswordEncoder passwordEncoder;
	private final LoginThrottle loginThrottle;
	private final AppProperties properties;
	private final Clock clock;
	/** Hashed once at start-up: a login for an unknown email still costs one password comparison. */
	private final String dummyHash;

	AuthService(UserRepository users, PasswordEncoder passwordEncoder, LoginThrottle loginThrottle,
			AppProperties properties, Clock clock) {
		this.users = users;
		this.passwordEncoder = passwordEncoder;
		this.loginThrottle = loginThrottle;
		this.properties = properties;
		this.clock = clock;
		this.dummyHash = passwordEncoder.encode("this-password-belongs-to-nobody");
	}

	@Transactional
	public UserAccount register(String email, String rawPassword, String displayName) {
		String normalized = UserAccount.normalizeEmail(email);
		if (users.existsByEmail(normalized)) {
			throw new EmailTakenException();
		}
		Role role = properties.normalizedAdminEmails().contains(normalized) ? Role.ADMIN : Role.USER;
		return users.save(new UserAccount(normalized, passwordEncoder.encode(rawPassword), displayName, role,
				clock.instant()));
	}

	/** Throttled by (ip, email); the same answer for an unknown email and a wrong password. */
	@Transactional(readOnly = true)
	public UserAccount login(String email, String rawPassword, String ip) {
		String normalized = UserAccount.normalizeEmail(email);
		loginThrottle.checkAllowed(ip, normalized);
		UserAccount user = users.findByEmail(normalized).orElse(null);
		String hash = user == null ? dummyHash : user.passwordHash();
		if (!passwordEncoder.matches(rawPassword, hash) || user == null) {
			loginThrottle.recordFailure(ip, normalized);
			throw new InvalidCredentialsException();
		}
		loginThrottle.clear(ip, normalized);
		return user;
	}

	@Transactional(readOnly = true)
	public UserAccount require(UUID userId) {
		return users.findById(userId).orElseThrow(UserNotFoundException::new);
	}
}
