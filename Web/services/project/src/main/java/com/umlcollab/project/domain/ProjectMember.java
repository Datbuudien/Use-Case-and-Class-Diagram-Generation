package com.umlcollab.project.domain;

import jakarta.persistence.Column;
import jakarta.persistence.EmbeddedId;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** The membership table is the only source of truth for permissions. */
@Entity
@Table(name = "project_members")
public class ProjectMember {

	@EmbeddedId
	private ProjectMemberId id;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private ProjectRole role;

	@Column(name = "created_at", nullable = false)
	private Instant createdAt;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	protected ProjectMember() {
		// for JPA
	}

	public ProjectMember(UUID projectId, UUID userId, ProjectRole role, Instant now) {
		this.id = new ProjectMemberId(projectId, userId);
		this.role = role;
		this.createdAt = now;
		this.updatedAt = now;
	}

	public void changeRole(ProjectRole newRole, Instant now) {
		if (this.role == newRole) {
			return;
		}
		this.role = newRole;
		this.updatedAt = now;
	}

	public UUID projectId() {
		return id.projectId();
	}

	public UUID userId() {
		return id.userId();
	}

	public ProjectRole role() {
		return role;
	}

	public Instant createdAt() {
		return createdAt;
	}

	public Instant updatedAt() {
		return updatedAt;
	}
}
