package com.umlcollab.gateway.error;

import java.nio.charset.StandardCharsets;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.http.MediaType;
import org.springframework.http.server.reactive.ServerHttpResponse;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

/**
 * Every refusal the gateway writes itself uses the same shape as the services behind it (RFC 9457), so the web app
 * needs one error handler for the whole platform. The body is written by hand: this runs on paths where a message
 * converter is not involved, and the texts are constants of this class rather than anything a caller supplied.
 */
public final class Problems {

	public static final String TYPE_PREFIX = "https://uml-collab.local/problems/";

	private Problems() {
	}

	public static Mono<Void> write(ServerWebExchange exchange, HttpStatusCode status, String type, String detail) {
		return write(exchange.getResponse(), status, type, detail);
	}

	public static Mono<Void> write(ServerHttpResponse response, HttpStatusCode status, String type, String detail) {
		return write(response, status, type, detail, Map.of());
	}

	/**
	 * With RFC 9457 extension members after the standard ones: a number is written as it is, anything else as a
	 * string. Iterated in the map's order, so pass an ordered map for a stable body.
	 */
	public static Mono<Void> write(ServerWebExchange exchange, HttpStatusCode status, String type, String detail,
			Map<String, ?> extensions) {
		return write(exchange.getResponse(), status, type, detail, extensions);
	}

	private static Mono<Void> write(ServerHttpResponse response, HttpStatusCode status, String type, String detail,
			Map<String, ?> extensions) {
		response.setStatusCode(status);
		response.getHeaders().setContentType(MediaType.APPLICATION_PROBLEM_JSON);
		byte[] body = body(status, type, detail, extensions);
		response.getHeaders().setContentLength(body.length);
		return response.writeWith(Mono.just(response.bufferFactory().wrap(body)));
	}

	/** What to say about a status the gateway produced without a body of its own, such as a rate limit refusal. */
	public static Problem forStatus(HttpStatusCode status) {
		return switch (status.value()) {
			case 401 -> new Problem("unauthorized", "Sign in and try again");
			case 403 -> new Problem("forbidden", "This action is not allowed");
			case 404 -> new Problem("not-found", "No such endpoint");
			case 429 -> new Problem("rate-limited", "Too many requests; wait a moment and try again");
			case 503 -> new Problem("service-unavailable", "That part of the platform is not available right now");
			case 504 -> new Problem("timeout", "The service behind the gateway took too long");
			default -> new Problem("request-failed", "The request could not be completed");
		};
	}

	static byte[] body(HttpStatusCode status, String type, String detail, Map<String, ?> extensions) {
		String title = status instanceof HttpStatus known ? known.getReasonPhrase() : "Error";
		StringBuilder json = new StringBuilder("{\"type\":\"%s%s\",\"title\":\"%s\",\"status\":%d,\"detail\":\"%s\""
			.formatted(TYPE_PREFIX, escape(type), escape(title), status.value(), escape(detail)));
		extensions.forEach((name, value) -> {
			json.append(",\"").append(escape(name)).append("\":");
			if (value instanceof Number number) {
				json.append(number);
			}
			else {
				json.append('"').append(escape(String.valueOf(value))).append('"');
			}
		});
		return json.append('}').toString().getBytes(StandardCharsets.UTF_8);
	}

	private static String escape(String value) {
		return value.replace("\\", "\\\\").replace("\"", "\\\"");
	}

	/** The `type` suffix the web app switches on, and the sentence shown when it has no better text. */
	public record Problem(String type, String detail) {
	}
}
