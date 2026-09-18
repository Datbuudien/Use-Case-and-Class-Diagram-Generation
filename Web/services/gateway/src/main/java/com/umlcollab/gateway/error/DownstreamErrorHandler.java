package com.umlcollab.gateway.error;

import com.umlcollab.gateway.error.Problems.Problem;
import java.net.ConnectException;
import java.net.UnknownHostException;
import java.util.concurrent.TimeoutException;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.webflux.error.ErrorWebExceptionHandler;
import org.springframework.core.annotation.Order;
import org.springframework.http.HttpStatus;
import org.springframework.http.HttpStatusCode;
import org.springframework.stereotype.Component;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

/**
 * Turns a failure to reach a service into an honest answer. Services that do not exist yet (the AI and statistics
 * services arrive in later milestones) are routed all the same, so a call to them fails to connect, or fails to
 * resolve a host name inside the Docker network — both mean the same thing to the caller: the feature is not
 * available. The gateway never invents a reply on their behalf.
 */
@Component
@Order(-2) // before Boot's own error handler
public class DownstreamErrorHandler implements ErrorWebExceptionHandler {

	private static final Logger log = LoggerFactory.getLogger(DownstreamErrorHandler.class);

	@Override
	public Mono<Void> handle(ServerWebExchange exchange, Throwable error) {
		if (exchange.getResponse().isCommitted()) {
			return Mono.error(error);
		}
		HttpStatusCode status = statusOf(error);
		if (status.is5xxServerError()) {
			log.error("{} {} could not be served", exchange.getRequest().getMethod(),
					exchange.getRequest().getPath().value(), error);
		}
		Problem problem = Problems.forStatus(status);
		return Problems.write(exchange, status, problem.type(), problem.detail());
	}

	private static HttpStatusCode statusOf(Throwable error) {
		for (Throwable cause = error; cause != null; cause = cause.getCause()) {
			if (cause instanceof ResponseStatusException status) {
				return status.getStatusCode();
			}
			// AnnotatedConnectException (reactor-netty) extends ConnectException, so it is covered here too.
			if (cause instanceof ConnectException || cause instanceof UnknownHostException) {
				return HttpStatus.SERVICE_UNAVAILABLE;
			}
			if (cause instanceof TimeoutException) {
				return HttpStatus.GATEWAY_TIMEOUT;
			}
			if (cause.getCause() == cause) {
				break;
			}
		}
		return HttpStatus.INTERNAL_SERVER_ERROR;
	}
}
