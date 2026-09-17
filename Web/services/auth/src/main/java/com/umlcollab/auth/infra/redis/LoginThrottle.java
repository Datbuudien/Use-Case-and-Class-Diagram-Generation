package com.umlcollab.auth.infra.redis;

import com.umlcollab.auth.domain.AuthExceptions.LoginThrottledException;
import com.umlcollab.auth.config.AppProperties;
import java.time.Duration;
import java.util.Optional;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;

/** Counts failed logins per IP and email; too many in a row and that pair has to wait. */
@Service
public class LoginThrottle {

	private static final String KEY = "login-fail:";

	private final StringRedisTemplate redis;
	private final int maxFailures;
	private final Duration window;

	LoginThrottle(StringRedisTemplate redis, AppProperties properties) {
		this.redis = redis;
		this.maxFailures = properties.login().maxFailures();
		this.window = properties.login().failureWindow();
	}

	public void checkAllowed(String ip, String email) {
		String key = key(ip, email);
		long failures = Optional.ofNullable(redis.opsForValue().get(key)).map(Long::parseLong).orElse(0L);
		if (failures >= maxFailures) {
			Long remaining = redis.getExpire(key);
			throw new LoginThrottledException(Duration.ofSeconds(remaining == null || remaining < 0 ? window.toSeconds() : remaining));
		}
	}

	public void recordFailure(String ip, String email) {
		String key = key(ip, email);
		Long failures = redis.opsForValue().increment(key);
		if (failures != null && failures == 1L) {
			redis.expire(key, window);
		}
	}

	public void clear(String ip, String email) {
		redis.delete(key(ip, email));
	}

	private static String key(String ip, String email) {
		return KEY + ip + ":" + email;
	}
}
