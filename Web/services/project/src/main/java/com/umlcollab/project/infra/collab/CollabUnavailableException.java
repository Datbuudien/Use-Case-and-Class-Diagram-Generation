package com.umlcollab.project.infra.collab;

/** The collaboration service could not be reached, or refused a call that should have worked. */
public class CollabUnavailableException extends RuntimeException {

	public CollabUnavailableException(String message, Throwable cause) {
		super(message, cause);
	}
}
