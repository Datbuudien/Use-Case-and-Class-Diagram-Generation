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

	/** The same project, changed at `edited` when that is later than the last change to the project itself. */
	public MemberProject editedAt(Instant edited) {
		return edited == null || !edited.isAfter(updatedAt) ? this
				: new MemberProject(id, name, ownerId, visibility, createdAt, edited, role);
	}
}
