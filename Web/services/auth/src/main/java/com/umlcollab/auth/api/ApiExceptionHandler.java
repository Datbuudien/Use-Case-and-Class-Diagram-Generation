package com.umlcollab.auth.api;

import com.umlcollab.auth.domain.AuthExceptions.EmailTakenException;
import com.umlcollab.auth.domain.AuthExceptions.InvalidCredentialsException;
import com.umlcollab.auth.domain.AuthExceptions.InvalidRefreshTokenException;
import com.umlcollab.auth.domain.AuthExceptions.LoginThrottledException;
import com.umlcollab.auth.domain.AuthExceptions.OriginNotAllowedException;
import com.umlcollab.auth.domain.AuthExceptions.UserNotFoundException;
import java.net.URI;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.RedisConnectionFailureException;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/** Every failure leaves as a ProblemDetail (RFC 9457); the web app maps the last segment of `type` to a message. */
@RestControllerAdvice
class ApiExceptionHandler {

	private static final Logger log = LoggerFactory.getLogger(ApiExceptionHandler.class);
	private static final String TYPE_PREFIX = "https://uml-collab.local/problems/";

	@ExceptionHandler(InvalidCredentialsException.class)
	ProblemDetail invalidCredentials(InvalidCredentialsException e) {
		return problem(HttpStatus.UNAUTHORIZED, "invalid-credentials", e.getMessage());
	}

	@ExceptionHandler(EmailTakenException.class)
	ProblemDetail emailTaken(EmailTakenException e) {
		return problem(HttpStatus.CONFLICT, "email-taken", e.getMessage());
	}

	@ExceptionHandler(LoginThrottledException.class)
	ResponseEntity<ProblemDetail> throttled(LoginThrottledException e) {
		ProblemDetail detail = problem(HttpStatus.TOO_MANY_REQUESTS, "login-throttled", e.getMessage());
		detail.setProperty("retryAfterSeconds", e.retryAfter().toSeconds());
		return ResponseEntity.status(HttpStatus.TOO_MANY_REQUESTS)
				.header(HttpHeaders.RETRY_AFTER, String.valueOf(e.retryAfter().toSeconds()))
				.body(detail);
	}

	@ExceptionHandler(InvalidRefreshTokenException.class)
	ProblemDetail invalidRefresh(InvalidRefreshTokenException e) {
		return problem(HttpStatus.UNAUTHORIZED, "invalid-refresh", e.getMessage());
	}

	@ExceptionHandler(OriginNotAllowedException.class)
	ProblemDetail origin(OriginNotAllowedException e) {
		return problem(HttpStatus.FORBIDDEN, "origin-not-allowed", e.getMessage());
	}

	@ExceptionHandler(UserNotFoundException.class)
	ProblemDetail notFound(UserNotFoundException e) {
		return problem(HttpStatus.NOT_FOUND, "not-found", e.getMessage());
	}

	@ExceptionHandler(MethodArgumentNotValidException.class)
	ProblemDetail invalid(MethodArgumentNotValidException e) {
		ProblemDetail detail = problem(HttpStatus.BAD_REQUEST, "validation", "Request is invalid");
		detail.setProperty("errors", e.getFieldErrors()
				.stream()
				.map(field -> Map.of("field", field.getField(), "message", String.valueOf(field.getDefaultMessage())))
				.toList());
		return detail;
	}

	/** Sessions and throttling live in Redis: without it, refuse rather than let logins through unchecked. */
	@ExceptionHandler(RedisConnectionFailureException.class)
	ProblemDetail redisDown(RedisConnectionFailureException e) {
		log.error("Redis is unavailable", e);
		return problem(HttpStatus.SERVICE_UNAVAILABLE, "service-unavailable", "Sessions are temporarily unavailable");
	}

	private static ProblemDetail problem(HttpStatus status, String type, String detail) {
		ProblemDetail problem = ProblemDetail.forStatusAndDetail(status, detail);
		problem.setType(URI.create(TYPE_PREFIX + type));
		return problem;
	}
}
