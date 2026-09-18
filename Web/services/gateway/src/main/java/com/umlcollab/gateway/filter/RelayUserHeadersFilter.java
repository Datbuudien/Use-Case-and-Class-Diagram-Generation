package com.umlcollab.gateway.filter;

import java.util.UUID;
import java.util.regex.Pattern;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationToken;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

/**
 * Adds the two headers the services behind the gateway expect. Both are for logs and support only: every service
 * verifies the token itself and takes the identity from it, never from a header (defence in depth — a service reached
 * from inside the Docker network without passing here must not be fooled either).
 *
 * <p>Runs after authentication, and after {@link StripSpoofedHeadersFilter} has removed whatever the client sent
 * under these names.
 */
@Component
public class RelayUserHeadersFilter implements GlobalFilter, Ordered {

	public static final String USER_ID = "X-User-Id";
	public static final String REQUEST_ID = "X-Request-Id";

	/** A request id travels into log files, so only a short, boring token is passed on. */
	private static final Pattern SAFE_REQUEST_ID = Pattern.compile("[A-Za-z0-9._-]{1,64}");

	@Override
	public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
		String requestId = requestId(exchange);
		exchange.getResponse().getHeaders().set(REQUEST_ID, requestId);
		return exchange.getPrincipal()
				.filter(JwtAuthenticationToken.class::isInstance)
				.cast(JwtAuthenticationToken.class)
				.map(authentication -> withHeaders(exchange, requestId, authentication.getToken().getSubject()))
				.defaultIfEmpty(withHeaders(exchange, requestId, null))
				.flatMap(chain::filter);
	}

	private static ServerWebExchange withHeaders(ServerWebExchange exchange, String requestId, String userId) {
		return exchange.mutate().request(request -> request.headers(headers -> {
			headers.set(REQUEST_ID, requestId);
			if (userId != null) {
				headers.set(USER_ID, userId);
			}
		})).build();
	}

	private static String requestId(ServerWebExchange exchange) {
		String fromClient = exchange.getRequest().getHeaders().getFirst(REQUEST_ID);
		return fromClient != null && SAFE_REQUEST_ID.matcher(fromClient).matches() ? fromClient
				: UUID.randomUUID().toString();
	}

	@Override
	public int getOrder() {
		return 0;
	}
}
