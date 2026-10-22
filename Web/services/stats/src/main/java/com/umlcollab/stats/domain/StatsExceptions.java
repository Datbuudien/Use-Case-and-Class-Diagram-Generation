package com.umlcollab.stats.domain;

/** The failures the API turns into problem responses. */
public final class StatsExceptions {

	private StatsExceptions() {
	}

	/** Also what a caller sees for a project they are not a member of: it cannot tell the two apart. */
	public static class NotFoundException extends RuntimeException {

		public NotFoundException(String what) {
			super("No such " + what);
		}
	}

	public static class InvalidRequestException extends RuntimeException {

		public InvalidRequestException(String message) {
			super(message);
		}
	}

	/** Another part of the platform this answer depends on (Redis, the project service) cannot be reached. */
	public static class DependencyUnavailableException extends RuntimeException {

		private final String dependency;

		public DependencyUnavailableException(String dependency, Throwable cause) {
			super(dependency + " is unavailable", cause);
			this.dependency = dependency;
		}

		public String dependency() {
			return dependency;
		}
	}
}
