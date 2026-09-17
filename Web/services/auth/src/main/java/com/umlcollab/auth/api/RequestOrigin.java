package com.umlcollab.auth.api;

import com.umlcollab.auth.config.AppProperties;
import com.umlcollab.auth.domain.AuthExceptions.OriginNotAllowedException;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.http.HttpHeaders;
import org.springframework.stereotype.Component;

/**
 * Second lock on the endpoints that read the refresh cookie: besides SameSite=Strict, a browser request must come
 * from an allowed origin. Server-to-server calls send no Origin header and are unaffected.
 */
@Component
class RequestOrigin {

	private final AppProperties properties;

	RequestOrigin(AppProperties properties) {
		this.properties = properties;
	}

	void verify(HttpServletRequest request) {
		String origin = request.getHeader(HttpHeaders.ORIGIN);
		if (origin != null && !properties.corsAllowedOrigins().contains(origin)) {
			throw new OriginNotAllowedException();
		}
	}
}
