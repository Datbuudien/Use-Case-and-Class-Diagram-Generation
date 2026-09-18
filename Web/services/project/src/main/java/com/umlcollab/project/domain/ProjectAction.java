package com.umlcollab.project.domain;

import static com.umlcollab.project.domain.ProjectRole.EDITOR;
import static com.umlcollab.project.domain.ProjectRole.OWNER;
import static com.umlcollab.project.domain.ProjectRole.VIEWER;

/**
 * The permission matrix of the platform, in one place: every use case names the action it performs and the role
 * needed for it is decided here, never in a controller.
 *
 * <pre>
 * Action                | owner | editor | viewer
 * ----------------------+-------+--------+-------
 * READ                  |   x   |    x   |   x
 * OPEN_COLLAB           |   x   |    x   |   x     (viewers join the document read-only)
 * RENAME                |   x   |    x   |
 * MANAGE_SNAPSHOTS      |   x   |    x   |         (viewers see the list, they do not write one)
 * MANAGE_SHARE_LINKS    |   x   |        |
 * MANAGE_MEMBERS        |   x   |        |
 * DELETE                |   x   |        |
 * </pre>
 */
public enum ProjectAction {

	READ(VIEWER),
	OPEN_COLLAB(VIEWER),
	RENAME(EDITOR),
	MANAGE_SNAPSHOTS(EDITOR),
	MANAGE_SHARE_LINKS(OWNER),
	MANAGE_MEMBERS(OWNER),
	DELETE(OWNER);

	private final ProjectRole minimum;

	ProjectAction(ProjectRole minimum) {
		this.minimum = minimum;
	}

	public ProjectRole minimum() {
		return minimum;
	}

	public boolean allowedFor(ProjectRole role) {
		return role.atLeast(minimum);
	}
}
