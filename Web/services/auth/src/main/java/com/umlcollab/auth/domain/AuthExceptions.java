package com.umlcollab.auth.domain;

import java.time.Duration;

/** Failures that the API turns into a ProblemDetail. Messages never say whether an email exists. */
public final class AuthExceptions {

	private AuthExceptions() {
	}

	public static class InvalidCredentialsException extends RuntimeException {

		public InvalidCredentialsException() {
			super("Email or password is incorrect");
		}
	}

	public static class EmailTakenException extends RuntimeException {

		public EmailTakenException() {
			super("An account with this email already exists");
		}
	}

	public static class LoginThrottledException extends RuntimeException {

		private final Duration retryAfter;

		public LoginThrottledException(Duration retryAfter) {
			super("Too many failed login attempts");
			this.retryAfter = retryAfter;
		}

		public Duration retryAfter() {
			return retryAfter;
		}
	}

	public static class InvalidRefreshTokenException extends RuntimeException {

		public InvalidRefreshTokenException() {
			super("Refresh token is missing, expired or already used");
		}
	}

	public static class OriginNotAllowedException extends RuntimeException {

		public OriginNotAllowedException() {
			super("Request origin is not allowed");
		}
	}

	public static class UserNotFoundException extends RuntimeException {

		public UserNotFoundException() {
			super("Account no longer exists");
		}
	}
}
