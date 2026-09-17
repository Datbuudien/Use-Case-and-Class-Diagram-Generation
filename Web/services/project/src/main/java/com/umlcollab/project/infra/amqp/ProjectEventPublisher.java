package com.umlcollab.project.infra.amqp;

import com.umlcollab.project.application.ProjectDeletedEvent;
import com.umlcollab.project.config.AppProperties;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.AmqpException;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.stereotype.Component;
import org.springframework.transaction.event.TransactionPhase;
import org.springframework.transaction.event.TransactionalEventListener;

/**
 * Turns domain events into messages once the transaction that raised them has committed. A rolled back delete
 * therefore never reaches the collaboration service, which would otherwise drop a document that still exists.
 */
@Component
class ProjectEventPublisher {

	static final String PROJECT_DELETED = "project.deleted";

	private static final Logger log = LoggerFactory.getLogger(ProjectEventPublisher.class);

	private final RabbitTemplate rabbit;
	private final AppProperties properties;

	ProjectEventPublisher(RabbitTemplate rabbit, AppProperties properties) {
		this.rabbit = rabbit;
		this.properties = properties;
	}

	@TransactionalEventListener(phase = TransactionPhase.AFTER_COMMIT)
	void onProjectDeleted(ProjectDeletedEvent event) {
		EventEnvelope envelope = EventEnvelope.of(PROJECT_DELETED, event.occurredAt(),
				new ProjectDeletedPayload(event.projectId(), event.ownerId()));
		try {
			rabbit.convertAndSend(properties.events().exchange(), PROJECT_DELETED, envelope);
			log.info("Published {} for project {}", PROJECT_DELETED, event.projectId());
		}
		catch (AmqpException e) {
			// The deletion is already committed, so answering with an error would be a lie. The message is
			// dropped instead and logged loudly: until it is replayed, the collaboration service keeps a
			// document for a project that no longer exists. An outbox table would close that gap.
			log.error("Project {} was deleted but {} could not be published", event.projectId(), PROJECT_DELETED, e);
		}
	}

	record ProjectDeletedPayload(UUID projectId, UUID ownerId) {
	}
}
