package com.umlcollab.stats.infra.redis;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.QuotaStore;
import com.umlcollab.stats.domain.StatsExceptions.DependencyUnavailableException;
import java.time.Instant;
import java.time.ZoneId;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.OptionalLong;
import java.util.TreeMap;
import java.util.UUID;
import java.util.function.Supplier;
import org.springframework.dao.DataAccessException;
import org.springframework.data.redis.core.Cursor;
import org.springframework.data.redis.core.ScanOptions;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Component;

/**
 * Plain string values, as the AI service and the gateway read them: a limit is the decimal number of tokens. A value
 * that is not a number is treated as no limit at all, which is also what the gateway does with it.
 */
@Component
class RedisQuotaStore implements QuotaStore {

	private final StringRedisTemplate redis;
	private final ZoneId zone;

	RedisQuotaStore(StringRedisTemplate redis, AppProperties properties) {
		this.redis = redis;
		this.zone = properties.zone();
	}

	@Override
	public long usedOn(UUID userId, Instant now) {
		String used = call(() -> redis.opsForValue().get(QuotaKeys.tokens(userId, now, zone)));
		return number(used).orElse(0);
	}

	@Override
	public OptionalLong limitOf(UUID userId) {
		return number(call(() -> redis.opsForValue().get(QuotaKeys.limit(userId))));
	}

	@Override
	public void setLimit(UUID userId, long dailyTokens) {
		call(() -> {
			redis.opsForValue().set(QuotaKeys.limit(userId), Long.toString(dailyTokens));
			return null;
		});
	}

	@Override
	public boolean clearLimit(UUID userId) {
		return Boolean.TRUE.equals(call(() -> redis.delete(QuotaKeys.limit(userId))));
	}

	/** SCAN, not KEYS: walking the key space in steps does not block Redis for the AI service and the gateway. */
	@Override
	public Map<UUID, Long> limits(int max) {
		return call(() -> {
			List<String> keys = new ArrayList<>();
			ScanOptions options = ScanOptions.scanOptions().match(QuotaKeys.LIMIT_PREFIX + "*").count(500).build();
			try (Cursor<String> cursor = redis.scan(options)) {
				while (cursor.hasNext() && keys.size() < max) {
					keys.add(cursor.next());
				}
			}
			Map<UUID, Long> limits = new TreeMap<>();
			if (keys.isEmpty()) {
				return limits;
			}
			List<String> values = redis.opsForValue().multiGet(keys);
			for (int i = 0; i < keys.size(); i++) {
				UUID userId = userId(keys.get(i));
				OptionalLong limit = number(values == null ? null : values.get(i));
				if (userId != null && limit.isPresent()) {
					limits.put(userId, limit.getAsLong());
				}
			}
			return limits;
		});
	}

	private static UUID userId(String key) {
		try {
			return UUID.fromString(key.substring(QuotaKeys.LIMIT_PREFIX.length()));
		}
		catch (IllegalArgumentException e) {
			return null;
		}
	}

	private static OptionalLong number(String value) {
		if (value == null) {
			return OptionalLong.empty();
		}
		try {
			return OptionalLong.of(Long.parseLong(value));
		}
		catch (NumberFormatException e) {
			return OptionalLong.empty();
		}
	}

	private static <T> T call(Supplier<T> operation) {
		try {
			return operation.get();
		}
		catch (DataAccessException e) {
			throw new DependencyUnavailableException("redis", e);
		}
	}
}
