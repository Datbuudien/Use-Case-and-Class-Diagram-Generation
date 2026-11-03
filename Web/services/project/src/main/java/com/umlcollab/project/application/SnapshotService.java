package com.umlcollab.project.application;

import com.umlcollab.project.domain.ProjectAction;
import com.umlcollab.project.infra.collab.CollabClient;
import com.umlcollab.project.infra.collab.CollabClient.RestoreResult;
import com.umlcollab.project.infra.collab.CollabClient.SnapshotDetail;
import com.umlcollab.project.infra.collab.CollabClient.SnapshotSummary;
import com.umlcollab.project.infra.collab.CollabClient.SnapshotText;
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

	/** The IR a snapshot holds, for a preview: whoever may see the list may look inside one. */
	public SnapshotDetail get(UUID projectId, UUID snapshotId, UUID userId) {
		access.require(projectId, userId, ProjectAction.READ);
		return collab.getSnapshot(projectId, snapshotId);
	}

	public SnapshotSummary create(UUID projectId, UUID userId, SnapshotText text) {
		access.require(projectId, userId, ProjectAction.MANAGE_SNAPSHOTS);
		return collab.createSnapshot(projectId, userId, text);
	}

	/** Only the newest manual snapshot; the collaboration service holds the rule, because it holds the snapshots. */
	public SnapshotSummary overwrite(UUID projectId, UUID snapshotId, UUID userId, SnapshotText text) {
		access.require(projectId, userId, ProjectAction.MANAGE_SNAPSHOTS);
		return collab.overwriteSnapshot(projectId, snapshotId, userId, text);
	}

	public SnapshotSummary rename(UUID projectId, UUID snapshotId, UUID userId, SnapshotText text) {
		access.require(projectId, userId, ProjectAction.MANAGE_SNAPSHOTS);
		return collab.renameSnapshot(projectId, snapshotId, userId, text);
	}

	/**
	 * Writes the old state onto the live document, so everyone with the project open sees the rollback happen. The
	 * state being replaced is kept only when the person asked for it: `save` is null when they chose not to.
	 */
	public RestoreResult restore(UUID projectId, UUID snapshotId, UUID userId, SnapshotText save) {
		access.require(projectId, userId, ProjectAction.MANAGE_SNAPSHOTS);
		return collab.restoreSnapshot(projectId, snapshotId, userId, save);
	}
}
