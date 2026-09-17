package com.umlcollab.auth.api;

import com.umlcollab.auth.config.AppProperties;
import com.umlcollab.auth.infra.redis.RefreshTokenService.IssuedRefreshToken;
import java.time.Duration;
import org.springframework.http.ResponseCookie;
import org.springframework.stereotype.Component;

/**
 * The refresh cookie: httpOnly, SameSite=Strict and scoped to the auth endpoints as the browser sees them
 * (/api/auth through the gateway), so it is never sent to any other route.
 */
@Component
class RefreshCookies {

	static final String NAME = "refresh_token";

	private final AppProperties properties;

	RefreshCookies(AppProperties properties) {
		this.properties = properties;
	}

	ResponseCookie of(IssuedRefreshToken token) {
		return build(token.value(), token.ttl());
	}

	ResponseCookie cleared() {
		return build("", Duration.ZERO);
	}

	private ResponseCookie build(String value, Duration maxAge) {
		return ResponseCookie.from(NAME, value)
				.httpOnly(true)
				.secure(properties.refresh().secureCookie())
				.sameSite("Strict")
				.path(properties.refresh().cookiePath())
				.maxAge(maxAge)
				.build();
	}
}
