package com.umlcollab.project.application;

import com.umlcollab.project.domain.ProjectAction;
import com.umlcollab.project.infra.collab.CollabClient;
import com.umlcollab.project.infra.collab.CollabClient.RestoreResult;
import com.umlcollab.project.infra.collab.CollabClient.SnapshotSummary;
import java.util.List;
import java.util.UUID;
import org.springframework.stereotype.Service;

/**
 * Snapshots of a project, which live in the collaboration service together with the document they belong to. This
 * service keeps no copy of them: two stores of the same thing would disagree the first time one of them missed a
 * write. What is decided here is who may ask.
 *
 * <p>The call to the collaboration service deliberately happens outside a transaction: no database connection is
 * held open while the network is waited on.
 */
@Service
public class SnapshotService {

	private final ProjectAccessService access;
	private final CollabClient collab;

	SnapshotService(ProjectAccessService access, CollabClient collab) {
		this.access = access;
		this.collab = collab;
	}

	/** Everybody who may open the project may see what can be rolled back to, including a viewer. */
	public List<SnapshotSummary> list(UUID projectId, UUID userId) {
		access.require(projectId, userId, ProjectAction.READ);
		return collab.listSnapshots(projectId);
	}

	public SnapshotSummary create(UUID projectId, UUID userId) {
		access.require(projectId, userId, ProjectAction.MANAGE_SNAPSHOTS);
		return collab.createSnapshot(projectId, userId);
	}

	/** Writes the old state onto the live document, so everyone with the project open sees the rollback happen. */
	public RestoreResult restore(UUID projectId, UUID snapshotId, UUID userId) {
		access.require(projectId, userId, ProjectAction.MANAGE_SNAPSHOTS);
		return collab.restoreSnapshot(projectId, snapshotId, userId);
	}
}
