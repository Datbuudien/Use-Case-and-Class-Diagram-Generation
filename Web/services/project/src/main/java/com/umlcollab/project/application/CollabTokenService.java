package com.umlcollab.project.application;

import com.umlcollab.project.application.ProjectAccessService.ProjectAccess;
import com.umlcollab.project.domain.ProjectAction;
import com.umlcollab.project.infra.auth.AuthTokenClient;
import com.umlcollab.project.infra.auth.AuthTokenClient.CollabToken;
import java.util.UUID;
import org.springframework.stereotype.Service;

/**
 * The short-lived ticket the web app needs to open the collaboration WebSocket. The role travels inside the token,
 * so the collaboration service can refuse writes from a viewer without asking this service again.
 */
@Service
public class CollabTokenService {

	private final ProjectAccessService access;
	private final AuthTokenClient auth;

	CollabTokenService(ProjectAccessService access, AuthTokenClient auth) {
		this.access = access;
		this.auth = auth;
	}

	/** The call to auth deliberately happens outside a transaction: no database connection waits on the network. */
	public CollabToken issue(UUID projectId, UUID userId) {
		ProjectAccess granted = access.require(projectId, userId, ProjectAction.OPEN_COLLAB);
		return auth.mintCollabToken(userId, projectId, granted.role());
	}
}
