package com.umlcollab.stats.infra.amqp;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.times;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

import com.umlcollab.stats.application.IngestService;
import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.UsageRecord;
import io.micrometer.core.instrument.simple.SimpleMeterRegistry;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.ZoneId;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.AmqpRejectAndDontRequeueException;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageProperties;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.dao.TransientDataAccessResourceException;
import org.springframework.transaction.CannotCreateTransactionException;

/** What the listener does with each kind of failure; the broker side of it is in UsageIngestionIT. */
class UsageEventListenerTest {

	private static final AppProperties PROPERTIES = new AppProperties(ZoneId.of("Asia/Ho_Chi_Minh"),
			new AppProperties.Events("uml.events", "stats.usage", "uml.events.dlx", "stats.usage.dlq"),
			new AppProperties.StoreRetry(3, Duration.ofMillis(1)), null, null, null, null, null, null);

	private final IngestService ingest = mock(IngestService.class);
	private final SimpleMeterRegistry meters = new SimpleMeterRegistry();
	private final UsageEventListener listener = new UsageEventListener(new EventReader(), ingest, PROPERTIES,
			meters);

	@Test
	void storesAReadableEvent() {
		when(ingest.recordUsage(any())).thenReturn(IngestService.Result.STORED);

		listener.onMessage(usageMessage());

		verify(ingest).recordUsage(any(UsageRecord.class));
		assertThat(counted("usage", "stored")).isEqualTo(1);
	}

	@Test
	void countsADuplicateWithoutFailing() {
		when(ingest.recordUsage(any())).thenReturn(IngestService.Result.DUPLICATE);

		listener.onMessage(usageMessage());

		assertThat(counted("usage", "duplicate")).isEqualTo(1);
	}

	@Test
	void rejectsAnUnreadableMessageWithoutTouchingTheDatabase() {
		Message message = new Message("not json".getBytes(StandardCharsets.UTF_8), new MessageProperties());

		assertThatThrownBy(() -> listener.onMessage(message)).isInstanceOf(AmqpRejectAndDontRequeueException.class)
			.hasMessageContaining("body is not JSON");
		verifyNoInteractions(ingest);
		assertThat(counted("invalid", "invalid")).isEqualTo(1);
	}

	@Test
	void retriesADatabaseThatIsBrieflyUnavailable() {
		when(ingest.recordUsage(any())).thenThrow(new CannotCreateTransactionException("connection refused"))
			.thenThrow(new TransientDataAccessResourceException("deadlock"))
			.thenReturn(IngestService.Result.STORED);

		listener.onMessage(usageMessage());

		verify(ingest, times(3)).recordUsage(any());
		assertThat(counted("usage", "stored")).isEqualTo(1);
	}

	@Test
	void givesUpAfterTheLastRetry() {
		when(ingest.recordUsage(any())).thenThrow(new CannotCreateTransactionException("connection refused"));

		assertThatThrownBy(() -> listener.onMessage(usageMessage()))
			.isInstanceOf(AmqpRejectAndDontRequeueException.class)
			.hasCauseInstanceOf(CannotCreateTransactionException.class);
		// The first attempt and three retries.
		verify(ingest, times(4)).recordUsage(any());
		assertThat(counted("usage", "failed")).isEqualTo(1);
	}

	@Test
	void doesNotRetryAConstraintViolation() {
		when(ingest.recordUsage(any())).thenThrow(new DataIntegrityViolationException("check constraint"));

		assertThatThrownBy(() -> listener.onMessage(usageMessage()))
			.isInstanceOf(AmqpRejectAndDontRequeueException.class);
		verify(ingest, times(1)).recordUsage(any());
	}

	@Test
	void acknowledgesAnEventTypeItDoesNotCount() {
		String json = """
				{"eventId": "%s", "type": "project.deleted", "version": 1, "occurredAt": "2026-10-22T08:31:00Z",
				 "payload": {"projectId": "%s"}}
				""".formatted(UUID.randomUUID(), UUID.randomUUID());

		listener.onMessage(new Message(json.getBytes(StandardCharsets.UTF_8), new MessageProperties()));

		verifyNoInteractions(ingest);
		assertThat(counted("unknown", "ignored")).isEqualTo(1);
	}

	private double counted(String kind, String result) {
		return meters.get("stats.events").tag("kind", kind).tag("result", result).counter().count();
	}

	private static Message usageMessage() {
		String json = """
				{"eventId": "%s", "type": "usage.recorded", "version": 1, "occurredAt": "2026-10-22T08:30:12.345Z",
				 "payload": {"userId": "%s", "projectId": "%s", "jobId": "%s", "step": "usecase", "attempt": 0,
				             "requestedModel": "uml-default", "model": "uml-ollama", "tokensIn": 10, "tokensOut": 20,
				             "costUsd": 0.0, "notionalCostUsd": 0.0001, "latencyMs": 900, "status": "ok",
				             "cacheHit": false, "errorCode": null}}
				""".formatted(UUID.randomUUID(), UUID.randomUUID(), UUID.randomUUID(), UUID.randomUUID());
		return new Message(json.getBytes(StandardCharsets.UTF_8), new MessageProperties());
	}
}
