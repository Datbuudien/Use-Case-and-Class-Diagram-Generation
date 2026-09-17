package com.umlcollab.project.domain;

import java.time.Instant;
import java.util.UUID;

/** A project as one member sees it: the project row plus that member's own role. */
public record MemberProject(
		UUID id,
		String name,
		UUID ownerId,
		Visibility visibility,
		Instant createdAt,
		Instant updatedAt,
		ProjectRole role) {
}
