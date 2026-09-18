package com.umlcollab.gateway.filter;

import java.util.ArrayList;
import java.util.List;
import java.util.Locale;
import org.springframework.core.Ordered;
import org.springframework.http.server.reactive.ServerHttpRequest;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;
import reactor.core.publisher.Mono;

/**
 * Drops the headers a client must never be able to choose, before anything else reads them.
 *
 * <ul>
 * <li>{@code X-User-*} — identity. The gateway writes it after verifying the token; a service that trusted the
 * incoming one would let anybody act as anybody.</li>
 * <li>{@code X-Internal-*} — the shared secret of the internal APIs.</li>
 * <li>{@code X-Forwarded-*}, {@code Forwarded}, {@code X-Real-IP} — the client address. The gateway is the first hop,
 * so it writes these itself; keeping a client value would let somebody dodge the per-IP login throttle of the auth
 * service by inventing a new address for every attempt.</li>
 * </ul>
 *
 * Whole prefixes are removed rather than a fixed list of header names, so a header added to the platform later is
 * covered without touching this filter.
 */
@Component
public class StripSpoofedHeadersFilter implements WebFilter, Ordered {

	private static final List<String> SPOOFABLE_PREFIXES = List.of("x-user-", "x-internal-", "x-forwarded-");
	private static final List<String> SPOOFABLE_NAMES = List.of("forwarded", "x-real-ip");

	@Override
	public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
		List<String> present = new ArrayList<>(exchange.getRequest().getHeaders().headerNames());
		List<String> spoofed = present.stream().filter(StripSpoofedHeadersFilter::spoofable).toList();
		if (spoofed.isEmpty()) {
			return chain.filter(exchange);
		}
		ServerHttpRequest cleaned = exchange.getRequest()
				.mutate()
				.headers(headers -> spoofed.forEach(headers::remove))
				.build();
		return chain.filter(exchange.mutate().request(cleaned).build());
	}

	public static boolean spoofable(String headerName) {
		String name = headerName.toLowerCase(Locale.ROOT);
		return SPOOFABLE_NAMES.contains(name) || SPOOFABLE_PREFIXES.stream().anyMatch(name::startsWith);
	}

	@Override
	public int getOrder() {
		return Ordered.HIGHEST_PRECEDENCE + 1;
	}
}
