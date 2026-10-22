package com.umlcollab.stats.infra.amqp;

import com.umlcollab.stats.application.IngestService;
import com.umlcollab.stats.config.AppProperties;
import io.micrometer.core.instrument.Counter;
import io.micrometer.core.instrument.MeterRegistry;
import java.util.function.Supplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.amqp.AmqpRejectAndDontRequeueException;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageProperties;
import org.springframework.amqp.rabbit.annotation.RabbitListener;
import org.springframework.core.retry.RetryException;
import org.springframework.core.retry.RetryPolicy;
import org.springframework.core.retry.RetryTemplate;
import org.springframework.dao.DataIntegrityViolationException;
import org.springframework.stereotype.Component;

/**
 * Consumes `stats.usage`. Three ways out for a message:
 * <ul>
 * <li>stored, or recognised as a duplicate — acknowledged;</li>
 * <li>unreadable (not JSON, missing or malformed fields, unknown version) — straight to the dead letter queue, since
 * no retry can fix it;</li>
 * <li>readable but the database refuses it — retried in place with backoff, then dead-lettered. Storing is
 * idempotent, so moving the dead letter queue back onto `stats.usage` once the database is back is always safe.</li>
 * </ul>
 */
@Component
class UsageEventListener {

	private static final Logger log = LoggerFactory.getLogger(UsageEventListener.class);

	private final EventReader reader;
	private final IngestService ingest;
	private final RetryTemplate retry;
	private final MeterRegistry meters;

	UsageEventListener(EventReader reader, IngestService ingest, AppProperties properties, MeterRegistry meters) {
		this.reader = reader;
		this.ingest = ingest;
		this.meters = meters;
		AppProperties.StoreRetry settings = properties.storeRetry();
		this.retry = new RetryTemplate(RetryPolicy.builder()
			.maxRetries(settings.maxRetries())
			.delay(settings.delay())
			.multiplier(2)
			// A constraint violation is the data, not the database: retrying gives the same answer.
			.excludes(DataIntegrityViolationException.class)
			.build());
	}

	@RabbitListener(queues = "${app.events.queue}")
	void onMessage(Message message) {
		IncomingEvent event;
		try {
			event = reader.read(message.getBody());
		}
		catch (InvalidEventException e) {
			count("invalid", "invalid");
			MessageProperties props = message.getMessageProperties();
			log.warn("Dead-lettering message {} (routing key {}): {}", props.getMessageId(),
					props.getReceivedRoutingKey(), e.getMessage());
			throw new AmqpRejectAndDontRequeueException("Unreadable event: " + e.getMessage(), e);
		}

		switch (event) {
			case IncomingEvent.Usage usage ->
				store("usage", usage.usage().eventId().toString(), () -> ingest.recordUsage(usage.usage()));
			case IncomingEvent.Job job -> store("job", job.job().eventId().toString(), () -> ingest.recordJob(job.job()));
			case IncomingEvent.Unknown unknown -> {
				count("unknown", "ignored");
				log.debug("Ignoring event {} of type {}", unknown.eventId(), unknown.type());
			}
		}
	}

	private void store(String kind, String eventId, Supplier<IngestService.Result> write) {
		IngestService.Result result;
		try {
			result = retry.execute(write::get);
		}
		catch (RetryException e) {
			count(kind, "failed");
			log.error("Event {} could not be stored, dead-lettering it", eventId, e.getCause());
			throw new AmqpRejectAndDontRequeueException("Event " + eventId + " could not be stored", e.getCause());
		}
		if (result == IngestService.Result.DUPLICATE) {
			count(kind, "duplicate");
			log.debug("Event {} already stored", eventId);
		}
		else {
			count(kind, "stored");
		}
	}

	private void count(String kind, String result) {
		Counter.builder("stats.events").tag("kind", kind).tag("result", result).register(meters).increment();
	}
}
