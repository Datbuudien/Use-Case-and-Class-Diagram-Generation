package com.umlcollab.project.infra.amqp;

import java.time.Instant;
import java.time.format.DateTimeFormatter;
import java.util.UUID;

/**
 * The envelope every message of the platform shares. `eventId` is what makes consumers idempotent: a redelivery
 * carries the same id. Fields are plain JSON types so the wire format does not depend on mapper configuration.
 */
public record EventEnvelope(UUID eventId, String type, String occurredAt, int version, Object payload) {

	public static final int VERSION = 1;

	public static EventEnvelope of(String type, Instant occurredAt, Object payload) {
		return new EventEnvelope(UUID.randomUUID(), type, DateTimeFormatter.ISO_INSTANT.format(occurredAt), VERSION,
				payload);
	}
}
