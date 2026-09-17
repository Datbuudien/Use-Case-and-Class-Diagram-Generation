package com.umlcollab.project.domain;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.EnumType;
import jakarta.persistence.Enumerated;
import jakarta.persistence.Id;
import jakarta.persistence.Table;
import java.time.Instant;
import java.util.UUID;

/** A workspace: a name, the people who may open it, and a collaboration document that lives in the collab service. */
@Entity
@Table(name = "projects")
public class Project {

	public static final int NAME_MAX_LENGTH = 120;

	@Id
	private UUID id;

	@Column(nullable = false)
	private String name;

	@Column(name = "owner_id", nullable = false)
	private UUID ownerId;

	@Enumerated(EnumType.STRING)
	@Column(nullable = false)
	private Visibility visibility;

	@Column(name = "created_at", nullable = false)
	private Instant createdAt;

	@Column(name = "updated_at", nullable = false)
	private Instant updatedAt;

	@Column(name = "deleted_at")
	private Instant deletedAt;

	protected Project() {
		// for JPA
	}

	public Project(String name, UUID ownerId, Instant now) {
		this.id = UUID.randomUUID();
		this.name = normalizeName(name);
		this.ownerId = ownerId;
		this.visibility = Visibility.PRIVATE;
		this.createdAt = now;
		this.updatedAt = now;
	}

	/** Names are stored trimmed; validation on the request already rejects a blank or over-long one. */
	public static String normalizeName(String name) {
		return name.trim();
	}

	public void rename(String newName, Instant now) {
		String normalized = normalizeName(newName);
		if (normalized.equals(this.name)) {
			return;
		}
		this.name = normalized;
		touch(now);
	}

	/**
	 * Follows the share links of the project: `link` while at least one is still usable. An expiring link does not
	 * change this by itself (nothing runs at that moment), so the label only turns back to `private` on revocation.
	 */
	public void setVisibility(Visibility newVisibility, Instant now) {
		if (this.visibility == newVisibility) {
			return;
		}
		this.visibility = newVisibility;
		touch(now);
	}

	/** Only a pointer to the account shown as the owner; the membership table decides what anyone may do. */
	public void changeOwner(UUID newOwnerId, Instant now) {
		if (this.ownerId.equals(newOwnerId)) {
			return;
		}
		this.ownerId = newOwnerId;
		touch(now);
	}

	public void softDelete(Instant now) {
		if (this.deletedAt != null) {
			return;
		}
		this.deletedAt = now;
		touch(now);
	}

	public boolean isDeleted() {
		return deletedAt != null;
	}

	/** Every write that a member should see in the project list moves the project to the top of it. */
	public void touch(Instant now) {
		this.updatedAt = now;
	}

	public UUID id() {
		return id;
	}

	public String name() {
		return name;
	}

	public UUID ownerId() {
		return ownerId;
	}

	public Visibility visibility() {
		return visibility;
	}

	public Instant createdAt() {
		return createdAt;
	}

	public Instant updatedAt() {
		return updatedAt;
	}

	public Instant deletedAt() {
		return deletedAt;
	}
}
