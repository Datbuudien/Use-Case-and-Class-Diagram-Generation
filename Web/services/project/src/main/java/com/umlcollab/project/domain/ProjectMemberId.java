package com.umlcollab.project.domain;

import jakarta.persistence.Column;
import jakarta.persistence.Embeddable;
import java.io.Serializable;
import java.util.Objects;
import java.util.UUID;

/** One membership per (project, user). */
@Embeddable
public class ProjectMemberId implements Serializable {

	private static final long serialVersionUID = 1L;

	@Column(name = "project_id", nullable = false)
	private UUID projectId;

	@Column(name = "user_id", nullable = false)
	private UUID userId;

	protected ProjectMemberId() {
		// for JPA
	}

	public ProjectMemberId(UUID projectId, UUID userId) {
		this.projectId = projectId;
		this.userId = userId;
	}

	public UUID projectId() {
		return projectId;
	}

	public UUID userId() {
		return userId;
	}

	@Override
	public boolean equals(Object other) {
		if (this == other) {
			return true;
		}
		if (!(other instanceof ProjectMemberId id)) {
			return false;
		}
		return Objects.equals(projectId, id.projectId) && Objects.equals(userId, id.userId);
	}

	@Override
	public int hashCode() {
		return Objects.hash(projectId, userId);
	}
}
