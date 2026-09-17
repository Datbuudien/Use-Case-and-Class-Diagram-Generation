package com.umlcollab.project.infra.amqp;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.application.ProjectService;
import com.umlcollab.project.support.ApiTestBase;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.AmqpAdmin;
import org.springframework.amqp.core.AnonymousQueue;
import org.springframework.amqp.core.BindingBuilder;
import org.springframework.amqp.core.ExchangeBuilder;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.core.Queue;
import org.springframework.amqp.core.TopicExchange;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Deleting a project tells the rest of the platform, but only once the deletion is really in the database: the
 * collaboration service would otherwise throw away a document that still has a project.
 */
class ProjectDeletedEventIT extends ApiTestBase {

	private static final JsonMapper JSON = JsonMapper.builder().build();
	private static final long RECEIVE_TIMEOUT_MS = 5_000;

	@Autowired
	private AmqpAdmin amqpAdmin;

	@Autowired
	private RabbitTemplate rabbit;

	@Autowired
	private ProjectService projects;

	@Autowired
	private PlatformTransactionManager transactionManager;

	@Value("${app.events.exchange}")
	private String exchange;

	private String queueName;

	/** A fresh listening queue per test, so nothing from an earlier one can be mistaken for this one. */
	@BeforeEach
	void listenForProjectDeleted() {
		Queue queue = new AnonymousQueue();
		TopicExchange events = ExchangeBuilder.topicExchange(exchange).durable(true).build();
		amqpAdmin.declareQueue(queue);
		amqpAdmin.declareBinding(BindingBuilder.bind(queue).to(events).with("project.deleted"));
		queueName = queue.getName();
	}

	@Test
	void announcesADeletedProjectInTheAgreedEnvelope() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Temporary");

		assertThat(http.delete("/projects/" + projectId, owner.headers()).status()).isEqualTo(204);

		Message message = rabbit.receive(queueName, RECEIVE_TIMEOUT_MS);
		assertThat(message).as("no project.deleted message arrived").isNotNull();
		assertThat(message.getMessageProperties().getReceivedRoutingKey()).isEqualTo("project.deleted");
		assertThat(message.getMessageProperties().getReceivedDeliveryMode())
				.isEqualTo(MessageDeliveryMode.PERSISTENT);

		JsonNode envelope = JSON.readTree(new String(message.getBody(), StandardCharsets.UTF_8));
		assertThat(UUID.fromString(envelope.path("eventId").asString())).isNotNull();
		assertThat(envelope.path("type").asString()).isEqualTo("project.deleted");
		assertThat(envelope.path("version").asInt()).isEqualTo(1);
		assertThat(Instant.parse(envelope.path("occurredAt").asString())).isNotNull();
		assertThat(envelope.path("payload").path("projectId").asString()).isEqualTo(projectId.toString());
		assertThat(envelope.path("payload").path("ownerId").asString()).isEqualTo(owner.id().toString());
	}

	@Test
	void staysSilentWhenTheDeletionIsRolledBack() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Kept");

		new TransactionTemplate(transactionManager).executeWithoutResult(status -> {
			projects.delete(projectId, owner.id());
			status.setRollbackOnly();
		});

		assertThat(rabbit.receive(queueName, 1_000)).as("a rolled back delete must not be announced").isNull();
		assertThat(http.get("/projects/" + projectId, owner.headers()).status()).isEqualTo(200);
	}
}
