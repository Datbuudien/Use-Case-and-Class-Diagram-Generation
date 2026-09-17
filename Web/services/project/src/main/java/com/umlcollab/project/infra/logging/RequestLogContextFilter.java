package com.umlcollab.project.infra.logging;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import java.io.IOException;
import org.slf4j.MDC;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

/**
 * Copies the trace headers the gateway adds into the log context. They are for reading logs only: the identity of
 * the caller always comes from the verified JWT, never from X-User-Id, which a client could invent.
 */
@Component
public class RequestLogContextFilter extends OncePerRequestFilter {

	private static final String REQUEST_ID_HEADER = "X-Request-Id";
	private static final String GATEWAY_USER_HEADER = "X-User-Id";
	private static final String REQUEST_ID_KEY = "requestId";
	private static final String GATEWAY_USER_KEY = "gatewayUserId";

	@Override
	protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response, FilterChain chain)
			throws ServletException, IOException {
		put(REQUEST_ID_KEY, request.getHeader(REQUEST_ID_HEADER));
		put(GATEWAY_USER_KEY, request.getHeader(GATEWAY_USER_HEADER));
		try {
			chain.doFilter(request, response);
		}
		finally {
			MDC.remove(REQUEST_ID_KEY);
			MDC.remove(GATEWAY_USER_KEY);
		}
	}

	private static void put(String key, String value) {
		if (value != null && !value.isBlank()) {
			MDC.put(key, value);
		}
	}
}
