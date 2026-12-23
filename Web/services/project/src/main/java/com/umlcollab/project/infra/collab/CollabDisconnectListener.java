package com.umlcollab.project.infra.collab;

import com.umlcollab.project.application.ProjectAccessChangedEvent;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

/** Notify collaboration only after the new membership is visible to reconnecting clients. */
@Component
class CollabDisconnectListener {

	private static final Logger log = LoggerFactory.getLogger(CollabDisconnectListener.class);

	private final CollabClient collab;

	CollabDisconnectListener(CollabClient collab) {
		this.collab = collab;
	}

	@TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
	void onAccessChanged(ProjectAccessChangedEvent event) {
		try {
			collab.disconnect(event.projectId(), event.userId());
		}
		catch (CollabUnavailableException e) {
			log.error("Could not refresh connections for project {} member {}", event.projectId(), event.userId(), e);
		}
	}
}
