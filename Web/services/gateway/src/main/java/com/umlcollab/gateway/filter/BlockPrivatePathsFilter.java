package com.umlcollab.gateway.filter;

import com.umlcollab.gateway.error.Problems;
import java.net.URLDecoder;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import org.springframework.core.Ordered;
import org.springframework.http.HttpStatus;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;
import reactor.core.publisher.Mono;

/**
 * Internal APIs and management endpoints must not be reachable from outside, whichever service they belong to. This
 * runs before routing and before authentication, and answers 404 rather than 403: a caller learns nothing about what
 * exists behind the gateway.
 *
 * <p>The check looks at the raw path and at the decoded path, because a downstream service decodes `%2F` itself, and
 * it refuses `..` outright rather than trying to normalise a path somebody bent on purpose.
 */
@Component
public class BlockPrivatePathsFilter implements WebFilter, Ordered {

	private static final String HEALTH_PREFIX = "/actuator/health";

	@Override
	public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
		String raw = exchange.getRequest().getURI().getRawPath();
		if (!blocked(raw) && !blocked(decode(raw))) {
			return chain.filter(exchange);
		}
		return Problems.write(exchange, HttpStatus.NOT_FOUND, "not-found", "No such endpoint");
	}

	/** Exposed so the decision table can be tested without an HTTP request. */
	public static boolean blocked(String path) {
		String candidate = path.toLowerCase(Locale.ROOT);
		if (candidate.contains("..")) {
			return true;
		}
		// Whole segments, not substrings: a project may well be called "internal-tooling", and refusing to open it
		// would be a bug of this filter rather than a defence.
		List<String> segments = List.of(candidate.split("/"));
		if (segments.contains("internal")) {
			return true;
		}
		// The gateway's own health probe is the one management endpoint the outside may see; anything else, on this
		// service or on a service behind it, stays private.
		return segments.contains("actuator") && !isHealth(candidate);
	}

	private static boolean isHealth(String path) {
		return path.equals(HEALTH_PREFIX) || path.startsWith(HEALTH_PREFIX + "/");
	}

	private static String decode(String path) {
		try {
			return URLDecoder.decode(path, StandardCharsets.UTF_8);
		}
		catch (IllegalArgumentException e) {
			// A path that is not valid percent-encoding is not a path this platform serves.
			return path;
		}
	}

	@Override
	public int getOrder() {
		return Ordered.HIGHEST_PRECEDENCE;
	}
}
