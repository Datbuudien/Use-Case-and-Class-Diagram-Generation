package com.umlcollab.gateway.error;

import com.umlcollab.gateway.error.Problems.Problem;
import org.springframework.core.Ordered;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.server.reactive.ServerHttpResponse;
import org.springframework.http.server.reactive.ServerHttpResponseDecorator;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ServerWebExchange;
import org.springframework.web.server.WebFilter;
import org.springframework.web.server.WebFilterChain;
import reactor.core.publisher.Mono;

/**
 * Gives a body to the refusals that the framework completes empty-handed. The rate limiter, for one, sets 429 and
 * closes the response, which leaves the browser with a status code and nothing to show the user; this turns it into
 * the same ProblemDetail every other refusal of the platform uses.
 *
 * <p>The response is wrapped early, so the wrapper is still the response object when a filter deep inside the
 * gateway completes it.
 */
@Component
public class ProblemBodyFilter implements WebFilter, Ordered {

	private static final String RETRY_AFTER_SECONDS = "1";

	@Override
	public Mono<Void> filter(ServerWebExchange exchange, WebFilterChain chain) {
		ServerHttpResponse response = new ServerHttpResponseDecorator(exchange.getResponse()) {

			@Override
			public Mono<Void> setComplete() {
				HttpStatusCode status = getStatusCode();
				// A content type means something already wrote a body; only the empty refusals are filled in.
				if (status == null || !status.isError() || getHeaders().getContentType() != null) {
					return super.setComplete();
				}
				if (status.value() == 429 && !getHeaders().containsHeader(HttpHeaders.RETRY_AFTER)) {
					getHeaders().set(HttpHeaders.RETRY_AFTER, RETRY_AFTER_SECONDS);
				}
				Problem problem = Problems.forStatus(status);
				return Problems.write(getDelegate(), status, problem.type(), problem.detail());
			}
		};
		return chain.filter(exchange.mutate().response(response).build());
	}

	@Override
	public int getOrder() {
		return Ordered.HIGHEST_PRECEDENCE + 5;
	}
}
