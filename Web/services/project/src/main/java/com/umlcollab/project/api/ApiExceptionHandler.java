package com.umlcollab.project.api;

import com.umlcollab.project.domain.ProjectExceptions.ConflictException;
import com.umlcollab.project.domain.ProjectExceptions.ForbiddenException;
import com.umlcollab.project.domain.ProjectExceptions.InvalidRequestException;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import com.umlcollab.project.infra.auth.AuthUnavailableException;
import com.umlcollab.project.infra.collab.CollabUnavailableException;
import java.net.URI;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.dao.DataIntegrityViolationException;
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

	@ExceptionHandler(ForbiddenException.class)
	ProblemDetail forbidden(ForbiddenException e) {
		return problem(HttpStatus.FORBIDDEN, "forbidden", e.getMessage());
	}

	@ExceptionHandler(ConflictException.class)
	ProblemDetail conflict(ConflictException e) {
		return problem(HttpStatus.CONFLICT, e.code(), e.getMessage());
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

	/** An id that is not a UUID, or a body that is not JSON: the same answer as a failed field validation. */
	@ExceptionHandler({ MethodArgumentTypeMismatchException.class, HttpMessageNotReadableException.class })
	ProblemDetail unreadable(Exception e) {
		return problem(HttpStatus.BAD_REQUEST, "validation", "Request is invalid");
	}

	/**
	 * Two requests that add the same membership at the same moment — a redeem link opened twice, a double-clicked
	 * button — race for the same primary key. One of them loses; the caller is already a member and a retry reads
	 * the row that the other request wrote.
	 */
	@ExceptionHandler(DataIntegrityViolationException.class)
	ProblemDetail raceLost(DataIntegrityViolationException e) {
		log.warn("A concurrent write lost the race", e);
		return problem(HttpStatus.CONFLICT, "conflict", "The project was changed at the same time; try again");
	}

	/** Collaboration tokens are signed by the auth service: without it, no diagram can be opened. */
	@ExceptionHandler(AuthUnavailableException.class)
	ProblemDetail authDown(AuthUnavailableException e) {
		log.error("The auth service did not issue a collaboration token", e);
		return problem(HttpStatus.SERVICE_UNAVAILABLE, "service-unavailable",
				"Collaboration tokens are temporarily unavailable");
	}

	/** Snapshots live in the collaboration service: without it they can neither be listed nor restored. */
	@ExceptionHandler(CollabUnavailableException.class)
	ProblemDetail collabDown(CollabUnavailableException e) {
		log.error("The collaboration service could not be reached", e);
		return problem(HttpStatus.SERVICE_UNAVAILABLE, "service-unavailable",
				"The collaboration service is temporarily unavailable");
	}

	private static ProblemDetail problem(HttpStatus status, String type, String detail) {
		ProblemDetail problem = ProblemDetail.forStatusAndDetail(status, detail);
		problem.setType(URI.create(TYPE_PREFIX + type));
		return problem;
	}
}
