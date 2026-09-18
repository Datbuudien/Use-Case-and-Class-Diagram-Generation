package com.umlcollab.gateway.config;

import java.net.InetSocketAddress;
import java.security.Principal;
import org.springframework.cloud.gateway.filter.ratelimit.KeyResolver;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Primary;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

/**
 * What a rate limit counts. Both resolvers are referenced from the route definitions in application.yml.
 *
 * <p>The client address is read from the connection, never from a header: the gateway is the first hop, and
 * {@code X-Forwarded-For} arriving from outside has already been dropped as unusable.
 */
@Configuration(proxyBeanMethods = false)
public class RateLimitKeys {

	/**
	 * Signed-in callers get their own budget; anonymous ones fall back to their address. Marked primary because the
	 * rate limiter of Spring Cloud Gateway wants one default resolver even though every route names the one it uses.
	 */
	@Bean
	@Primary
	KeyResolver userKeyResolver() {
		return exchange -> exchange.getPrincipal()
				.map(Principal::getName)
				.map("user:"::concat)
				.switchIfEmpty(Mono.fromSupplier(() -> ipKey(exchange)));
	}

	/** For endpoints that are used before anybody is signed in, such as login and registration. */
	@Bean
	KeyResolver ipKeyResolver() {
		return exchange -> Mono.just(ipKey(exchange));
	}

	private static String ipKey(ServerWebExchange exchange) {
		InetSocketAddress remote = exchange.getRequest().getRemoteAddress();
		return "ip:" + (remote == null ? "unknown" : remote.getAddress().getHostAddress());
	}
}
