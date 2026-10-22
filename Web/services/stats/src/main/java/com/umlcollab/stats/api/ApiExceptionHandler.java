package com.umlcollab.stats.api;

import com.umlcollab.stats.domain.StatsExceptions.DependencyUnavailableException;
import com.umlcollab.stats.domain.StatsExceptions.InvalidRequestException;
import com.umlcollab.stats.domain.StatsExceptions.NotFoundException;
import java.net.URI;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpStatus;
import org.springframework.http.ProblemDetail;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;
import org.springframework.web.method.annotation.MethodArgumentTypeMismatchException;

/** Every failure leaves as a ProblemDetail (RFC 9457); the web app maps the last segment of `type` to a message. */
@RestControllerAdvice
class ApiExceptionHandler {

	private static final Logger log = LoggerFactory.getLogger(ApiExceptionHandler.class);
	private static final String TYPE_PREFIX = "https://uml-collab.local/problems/";

	@ExceptionHandler(NotFoundException.class)
	ProblemDetail notFound(NotFoundException e) {
		return problem(HttpStatus.NOT_FOUND, "not-found", e.getMessage());
	}

	@ExceptionHandler(InvalidRequestException.class)
	ProblemDetail invalidRequest(InvalidRequestException e) {
		return problem(HttpStatus.BAD_REQUEST, "invalid-request", e.getMessage());
	}

	@ExceptionHandler(MethodArgumentNotValidException.class)
	ProblemDetail invalidBody(MethodArgumentNotValidException e) {
		ProblemDetail detail = problem(HttpStatus.BAD_REQUEST, "validation", "Request is invalid");
		detail.setProperty("errors", e.getFieldErrors()
				.stream()
				.map(field -> Map.of("field", field.getField(), "message", String.valueOf(field.getDefaultMessage())))
				.toList());
		return detail;
	}

	/** An id that is not a UUID, a day that is not a date, a body that is not JSON. */
	@ExceptionHandler({ MethodArgumentTypeMismatchException.class, HttpMessageNotReadableException.class })
	ProblemDetail unreadable(Exception e) {
		return problem(HttpStatus.BAD_REQUEST, "validation", "Request is invalid");
	}

	@ExceptionHandler(DependencyUnavailableException.class)
	ProblemDetail dependencyDown(DependencyUnavailableException e) {
		log.error("Cannot answer: {} is unavailable", e.dependency(), e);
		return problem(HttpStatus.SERVICE_UNAVAILABLE, "service-unavailable",
				"Statistics are temporarily unavailable");
	}

	private static ProblemDetail problem(HttpStatus status, String type, String detail) {
		ProblemDetail problem = ProblemDetail.forStatusAndDetail(status, detail);
		problem.setType(URI.create(TYPE_PREFIX + type));
		return problem;
	}
}
