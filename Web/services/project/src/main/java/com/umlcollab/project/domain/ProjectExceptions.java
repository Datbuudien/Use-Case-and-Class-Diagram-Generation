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

	/** A request that is well-formed but asks for something the domain does not allow. */
	public static class InvalidRequestException extends RuntimeException {

		public InvalidRequestException(String message) {
			super(message);
		}
	}
}
