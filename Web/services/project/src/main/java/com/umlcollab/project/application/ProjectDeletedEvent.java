package com.umlcollab.project.application;

import java.time.Instant;
import java.util.UUID;

/**
 * Raised inside the delete transaction and turned into a message only once that transaction commits, so no other
 * service ever hears about a deletion that was rolled back.
 */
public record ProjectDeletedEvent(UUID projectId, UUID ownerId, Instant occurredAt) {
}
