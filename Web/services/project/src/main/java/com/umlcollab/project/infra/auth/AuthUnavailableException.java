package com.umlcollab.project.infra.auth;

/** The auth service could not be reached or answered with an error: no collaboration token can be handed out. */
public class AuthUnavailableException extends RuntimeException {

	public AuthUnavailableException(String message, Throwable cause) {
		super(message, cause);
	}

	public AuthUnavailableException(String message) {
		super(message);
	}
}
