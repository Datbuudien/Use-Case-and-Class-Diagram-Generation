package com.umlcollab.stats.infra.amqp;

/** A message that no retry will ever make readable: it belongs in the dead letter queue. */
class InvalidEventException extends RuntimeException {

	InvalidEventException(String message) {
		super(message);
	}

	InvalidEventException(String message, Throwable cause) {
		super(message, cause);
	}
}
