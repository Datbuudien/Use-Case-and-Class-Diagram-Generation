package com.umlcollab.project.infra.collab;

import com.umlcollab.project.application.ProjectAccessRevokedEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

/**
 * Hangs up the sockets of a project after somebody has lost rights on it. Every client reconnects at once and asks
 * for a new collaboration token, which is minted from the membership as it is now: the one who was removed is
 * refused, and the one who was moved down to viewer comes back read-only.
 */
@Component
class CollabDisconnectListener {

	private static final Logger log = LoggerFactory.getLogger(CollabDisconnectListener.class);

	private final CollabClient collab;

	CollabDisconnectListener(CollabClient collab) {
		this.collab = collab;
	}

	@TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
	void onAccessRevoked(ProjectAccessRevokedEvent event) {
		try {
			collab.disconnect(event.projectId());
			log.info("Closed the connections of project {} after {} lost access", event.projectId(), event.userId());
		}
		catch (CollabUnavailableException e) {
			// The membership is already committed, so failing the request would be a lie. The consequence of this
			// warning is bounded: the collaboration token they are holding is good for at most five more minutes,
			// and the next one is refused.
			log.error("Access on project {} was revoked but its connections could not be closed", event.projectId(),
					e);
		}
	}
}
