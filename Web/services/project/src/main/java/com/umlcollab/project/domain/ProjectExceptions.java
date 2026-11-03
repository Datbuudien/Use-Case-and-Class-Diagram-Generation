package com.umlcollab.project.domain;

/**
 * Failures that the API turns into a ProblemDetail. A user who is not a member gets NotFound rather than Forbidden,
 * so that the API never reveals which project ids exist.
 */
public final class ProjectExceptions {

	private ProjectExceptions() {
	}

	public static class NotFoundException extends RuntimeException {

		public NotFoundException(String what) {
			super(what + " was not found");
		}
	}

	public static class ForbiddenException extends RuntimeException {

		public ForbiddenException(String message) {
			super(message);
		}
	}

	/**
	 * A request that clashes with the current state of something, such as overwriting a snapshot that may not be.
	 * `code` becomes the last segment of the problem type, so the web app can say which rule was broken.
	 */
	public static class ConflictException extends RuntimeException {

		private final String code;

		public ConflictException(String code, String message) {
			super(message);
			this.code = code;
		}

		public String code() {
			return code;
		}
	}

	/** A request that is well-formed but asks for something the domain does not allow. */
	public static class InvalidRequestException extends RuntimeException {

		public InvalidRequestException(String message) {
			super(message);
		}
	}
}
