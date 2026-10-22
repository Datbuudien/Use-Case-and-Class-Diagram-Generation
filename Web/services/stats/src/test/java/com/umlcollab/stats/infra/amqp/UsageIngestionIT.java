package com.umlcollab.stats.infra.amqp;

import static org.assertj.core.api.Assertions.assertThat;
import static org.awaitility.Awaitility.await;

import com.umlcollab.stats.TestcontainersConfiguration;
import com.umlcollab.stats.application.IngestService;
import com.umlcollab.stats.domain.UsageRecord;
import com.umlcollab.stats.domain.UsageStatus;
import java.math.BigDecimal;
import java.math.RoundingMode;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import org.junit.jupiter.api.Test;
import org.springframework.amqp.core.Message;
import org.springframework.amqp.core.MessageBuilder;
import org.springframework.amqp.core.MessageDeliveryMode;
import org.springframework.amqp.core.MessageProperties;
import org.springframework.amqp.rabbit.core.RabbitTemplate;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.context.annotation.Import;
import org.springframework.jdbc.core.simple.JdbcClient;

/**
 * Events go in through the real broker — published on uml.events with the routing key the AI service uses — and come
 * out as rows. The queue has a single consumer, so messages are handled in the order they were published: waiting
 * for the last one of a test to be stored means every earlier one has been handled.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.NONE)
@Import(TestcontainersConfiguration.class)
class UsageIngestionIT {

	private static final Duration WAIT = Duration.ofSeconds(10);
	private static final String EXCHANGE = "uml.events";
	private static final String DLQ = "stats.usage.dlq";

	@Autowired
	private RabbitTemplate rabbit;

	@Autowired
	private JdbcClient jdbc;

	@Autowired
	private IngestService ingest;

	@Test
	void storesAModelCallAndCountsItInItsDay() {
		UUID user = UUID.randomUUID();
		Usage call = new Usage(user, "uml-ollama", "2026-10-22T08:30:12.345Z", 1830, 1422, "0", "0.0041", "ok", false);

		publish(call);
		awaitStored(call.eventId);

		Map<String, Object> row = jdbc.sql("SELECT * FROM stats.usage_events WHERE event_id = ?")
			.param(call.eventId)
			.query()
			.singleRow();
		assertThat(row).containsEntry("user_id", user)
			.containsEntry("model", "uml-ollama")
			.containsEntry("step", "class")
			.containsEntry("attempt", 1)
			.containsEntry("requested_model", "uml-default")
			.containsEntry("tokens_in", 1830)
			.containsEntry("tokens_out", 1422)
			.containsEntry("latency_ms", 48210)
			.containsEntry("status", "ok")
			.containsEntry("outcome", "accepted")
			.containsEntry("cache_hit", false)
			.containsEntry("fallback", false)
			.containsEntry("error_code", null);
		assertThat((BigDecimal) row.get("notional_cost_usd")).isEqualByComparingTo("0.0041");
		assertThat(daily(user)).containsExactly(
				new Daily(LocalDate.parse("2026-10-22"), user, "uml-ollama", 1, 1830, 1422, dec("0"), dec("0.0041"), 0));
	}

	@Test
	void ignoresAnEventItHasAlreadyStored() {
		UUID user = UUID.randomUUID();
		Usage first = new Usage(user, "uml-ollama", "2026-10-22T08:00:00Z", 100, 50, "0", "0.001", "ok", false);
		// The same event id with other numbers: the copy that arrived first is the one that counts.
		Usage copy = first.withTokens(999, 999);
		Usage last = new Usage(user, "uml-gemini-flash", "2026-10-22T08:05:00Z", 1, 1, "0", "0", "ok", false);

		publish(first);
		publish(first);
		publish(copy);
		publish(last);
		awaitStored(last.eventId);

		assertThat(jdbc.sql("SELECT count(*) FROM stats.usage_events WHERE user_id = ?")
			.param(user)
			.query(Long.class)
			.single()).isEqualTo(2);
		assertThat(daily(user)).contains(new Daily(LocalDate.parse("2026-10-22"), user, "uml-ollama", 1, 100, 50,
				dec("0"), dec("0.001"), 0));
	}

	@Test
	void countsTwoCopiesRacingEachOtherOnce() throws Exception {
		UUID user = UUID.randomUUID();
		UsageRecord record = new UsageRecord(UUID.randomUUID(), Instant.parse("2026-10-22T09:00:00Z"), user, null,
				null, "edit", 0, "uml-default", "uml-ollama", 40, 60, dec("0"), dec("0.0002"), 1200, UsageStatus.OK,
				"accepted", false, false, null);
		int copies = 8;
		CountDownLatch start = new CountDownLatch(1);
		List<Future<IngestService.Result>> results = new ArrayList<>();
		try (ExecutorService pool = Executors.newFixedThreadPool(copies)) {
			for (int i = 0; i < copies; i++) {
				Callable<IngestService.Result> write = () -> {
					start.await();
					return ingest.recordUsage(record);
				};
				results.add(pool.submit(write));
			}
			start.countDown();
			List<IngestService.Result> outcomes = new ArrayList<>();
			for (Future<IngestService.Result> result : results) {
				outcomes.add(result.get());
			}
			assertThat(outcomes).containsOnlyOnce(IngestService.Result.STORED)
				.filteredOn(r -> r == IngestService.Result.DUPLICATE)
				.hasSize(copies - 1);
		}
		assertThat(daily(user)).containsExactly(new Daily(LocalDate.parse("2026-10-22"), user, "uml-ollama", 1, 40,
				60, dec("0"), dec("0.0002"), 0));
	}

	@Test
	void sumsCallsPerDayUserAndModel() {
		UUID a = UUID.randomUUID();
		UUID b = UUID.randomUUID();
		List<Usage> calls = List.of(
				// 23:59:59 on 21 October in Ho Chi Minh City; one second later it is the 22nd there, still the 21st
				// in UTC.
				new Usage(a, "uml-ollama", "2026-10-21T16:59:59Z", 100, 50, "0", "0.001", "ok", false),
				new Usage(a, "uml-ollama", "2026-10-21T17:00:00Z", 200, 80, "0", "0.002", "ok", false),
				new Usage(a, "uml-ollama", "2026-10-22T03:00:00Z", 300, 0, "0", "0", "timeout", false),
				// Answered from LiteLLM's cache: a request, but no tokens charged.
				new Usage(a, "uml-ollama", "2026-10-22T04:00:00Z", 200, 80, "0", "0", "ok", true),
				new Usage(a, "uml-gemini-flash", "2026-10-22T05:00:00Z", 1000, 500, "0.00155", "0.00155", "ok", false),
				new Usage(a, "uml-gemini-flash", "2026-10-22T06:00:00Z", 50, 0, "0", "0", "error", false),
				new Usage(b, "uml-ollama", "2026-10-22T05:00:00Z", 10, 5, "0", "0.00001", "ok", false));

		calls.forEach(this::publish);
		awaitStored(calls.getLast().eventId);

		LocalDate day21 = LocalDate.parse("2026-10-21");
		LocalDate day22 = LocalDate.parse("2026-10-22");
		assertThat(daily(a)).containsExactly(
				new Daily(day21, a, "uml-ollama", 1, 100, 50, dec("0"), dec("0.001"), 0),
				new Daily(day22, a, "uml-gemini-flash", 2, 1050, 500, dec("0.00155"), dec("0.00155"), 1),
				new Daily(day22, a, "uml-ollama", 3, 500, 80, dec("0"), dec("0.002"), 1));
		assertThat(daily(b)).containsExactly(new Daily(day22, b, "uml-ollama", 1, 10, 5, dec("0"), dec("0.00001"), 0));
		// The running totals are exactly what summing the stored events gives.
		assertThat(rebuiltDaily(a)).isEqualTo(daily(a));
		assertThat(rebuiltDaily(b)).isEqualTo(daily(b));
	}

	@Test
	void deadLettersAMessageThatIsNotJson() {
		String messageId = "garbage-" + UUID.randomUUID();
		Message garbage = MessageBuilder.withBody("{\"eventId\": \"oops".getBytes(StandardCharsets.UTF_8))
			.setContentType(MessageProperties.CONTENT_TYPE_JSON)
			.setMessageId(messageId)
			.build();

		rabbit.send(EXCHANGE, "usage.recorded", garbage);

		Message dead = awaitDeadLetter(messageId);
		assertThat(new String(dead.getBody(), StandardCharsets.UTF_8)).isEqualTo("{\"eventId\": \"oops");
		assertThat(dead.getMessageProperties().getHeaders()).containsEntry("x-first-death-queue", "stats.usage")
			.containsEntry("x-first-death-reason", "rejected");
	}

	@Test
	void deadLettersAnEventWithMissingOrUnsupportedFields() {
		UUID user = UUID.randomUUID();
		Usage noUser = new Usage(user, "uml-ollama", "2026-10-22T08:00:00Z", 1, 1, "0", "0", "ok", false);
		Usage nextVersion = new Usage(user, "uml-ollama", "2026-10-22T08:00:00Z", 1, 1, "0", "0", "ok", false);

		send("usage.recorded", noUser.eventId.toString(), noUser.json().replace("\"userId\": \"" + user + "\",", ""));
		send("usage.recorded", nextVersion.eventId.toString(),
				nextVersion.json().replace("\"version\": 1", "\"version\": 2"));

		awaitDeadLetter(noUser.eventId.toString());
		awaitDeadLetter(nextVersion.eventId.toString());
		assertThat(jdbc.sql("SELECT count(*) FROM stats.usage_events WHERE event_id IN (?, ?)")
			.params(noUser.eventId, nextVersion.eventId)
			.query(Long.class)
			.single()).isZero();
	}

	@Test
	void storesEachJobStatusChangeOnce() {
		UUID job = UUID.randomUUID();
		UUID user = UUID.randomUUID();
		UUID project = UUID.randomUUID();
		UUID queued = UUID.randomUUID();
		UUID succeeded = UUID.randomUUID();
		UUID unknown = UUID.randomUUID();

		send("ai.job.queued", queued.toString(), jobJson(queued, "queued", job, user, project, null, 0, 0, 0));
		send("ai.job.queued", queued.toString(), jobJson(queued, "queued", job, user, project, null, 0, 0, 0));
		// A status this service does not know yet: acknowledged and dropped, not dead-lettered.
		send("ai.job.retried", unknown.toString(), jobJson(unknown, "retried", job, user, project, null, 0, 0, 0));
		send("ai.job.succeeded", succeeded.toString(),
				jobJson(succeeded, "succeeded", job, user, project, 81_250L, 3200, 2100, 1));

		await().atMost(WAIT)
			.until(() -> jdbc.sql("SELECT count(*) FROM stats.job_events WHERE event_id = ?")
				.param(succeeded)
				.query(Long.class)
				.single() == 1);

		List<Map<String, Object>> rows = jdbc
			.sql("SELECT type, status, duration_ms, total_tokens_in, total_tokens_out, repair_rounds"
					+ " FROM stats.job_events WHERE job_id = ? ORDER BY occurred_at, type")
			.param(job)
			.query()
			.listOfRows();
		assertThat(rows).hasSize(2);
		assertThat(rows.get(0)).containsEntry("type", "ai.job.queued").containsEntry("duration_ms", null);
		assertThat(rows.get(1)).containsEntry("type", "ai.job.succeeded")
			.containsEntry("status", "succeeded")
			.containsEntry("duration_ms", 81_250L)
			.containsEntry("total_tokens_in", 3200L)
			.containsEntry("total_tokens_out", 2100L)
			.containsEntry("repair_rounds", 1);
		assertThat(findDeadLetter(unknown.toString(), Duration.ofSeconds(1))).isNull();
	}

	// --- helpers -------------------------------------------------------------------------------------------------

	/** A `usage.recorded` event with the fields that vary between the tests. */
	private record Usage(UUID eventId, UUID userId, String model, String occurredAt, int tokensIn, int tokensOut,
			String costUsd, String notionalCostUsd, String status, boolean cacheHit) {

		Usage(UUID userId, String model, String occurredAt, int tokensIn, int tokensOut, String costUsd,
				String notionalCostUsd, String status, boolean cacheHit) {
			this(UUID.randomUUID(), userId, model, occurredAt, tokensIn, tokensOut, costUsd, notionalCostUsd, status,
					cacheHit);
		}

		Usage withTokens(int in, int out) {
			return new Usage(eventId, userId, model, occurredAt, in, out, costUsd, notionalCostUsd, status, cacheHit);
		}

		String json() {
			return """
					{"eventId": "%s", "type": "usage.recorded", "version": 1, "occurredAt": "%s",
					 "payload": {"userId": "%s", "projectId": "%s", "jobId": "%s", "step": "class", "attempt": 1,
					             "requestedModel": "uml-default", "model": "%s", "tokensIn": %d, "tokensOut": %d,
					             "costUsd": %s, "notionalCostUsd": %s, "latencyMs": 48210, "status": "%s",
					             "cacheHit": %s, "errorCode": null, "outcome": "accepted", "fallback": false}}
					""".formatted(eventId, occurredAt, userId, UUID.randomUUID(), UUID.randomUUID(), model, tokensIn,
					tokensOut, costUsd, notionalCostUsd, status, cacheHit);
		}
	}

	private record Daily(LocalDate day, UUID userId, String model, long requests, long tokensIn, long tokensOut,
			BigDecimal costUsd, BigDecimal notionalCostUsd, long errors) {
	}

	private void publish(Usage usage) {
		send("usage.recorded", usage.eventId.toString(), usage.json());
	}

	/** As the AI service publishes: persistent, JSON, message id = event id. */
	private void send(String routingKey, String messageId, String json) {
		Message message = MessageBuilder.withBody(json.getBytes(StandardCharsets.UTF_8))
			.setContentType(MessageProperties.CONTENT_TYPE_JSON)
			.setDeliveryMode(MessageDeliveryMode.PERSISTENT)
			.setMessageId(messageId)
			.build();
		rabbit.send(EXCHANGE, routingKey, message);
	}

	private void awaitStored(UUID eventId) {
		await().atMost(WAIT)
			.until(() -> jdbc.sql("SELECT count(*) FROM stats.usage_events WHERE event_id = ?")
				.param(eventId)
				.query(Long.class)
				.single() == 1);
	}

	private Message awaitDeadLetter(String messageId) {
		Message message = findDeadLetter(messageId, WAIT);
		assertThat(message).as("message %s never reached %s", messageId, DLQ).isNotNull();
		return message;
	}

	/** Reads the dead letter queue until the message turns up; others are dropped (they belong to other tests). */
	private Message findDeadLetter(String messageId, Duration timeout) {
		long deadline = System.nanoTime() + timeout.toNanos();
		while (System.nanoTime() < deadline) {
			Message message = rabbit.receive(DLQ, 200);
			if (message != null && messageId.equals(message.getMessageProperties().getMessageId())) {
				return message;
			}
		}
		return null;
	}

	private List<Daily> daily(UUID user) {
		return jdbc.sql("""
				SELECT day, user_id, model, requests, tokens_in, tokens_out, cost_usd, notional_cost_usd, errors
				FROM stats.usage_daily WHERE user_id = ? ORDER BY day, model""")
			.param(user)
			.query(Daily.class)
			.list();
	}

	/** The daily totals as they would be recomputed from scratch out of the event rows. */
	private List<Daily> rebuiltDaily(UUID user) {
		return jdbc.sql("""
				SELECT (occurred_at AT TIME ZONE 'Asia/Ho_Chi_Minh')::date AS day, user_id, model,
				       count(*) AS requests,
				       sum(CASE WHEN cache_hit THEN 0 ELSE tokens_in END) AS tokens_in,
				       sum(CASE WHEN cache_hit THEN 0 ELSE tokens_out END) AS tokens_out,
				       sum(cost_usd) AS cost_usd, sum(notional_cost_usd) AS notional_cost_usd,
				       count(*) FILTER (WHERE status <> 'ok') AS errors
				FROM stats.usage_events WHERE user_id = ?
				GROUP BY 1, 2, 3 ORDER BY 1, 3""")
			.param(user)
			.query(Daily.class)
			.list();
	}

	private static String jobJson(UUID eventId, String status, UUID job, UUID user, UUID project, Long durationMs,
			long tokensIn, long tokensOut, int repairRounds) {
		return """
				{"eventId": "%s", "type": "ai.job.%s", "version": 1, "occurredAt": "%s",
				 "payload": {"jobId": "%s", "userId": "%s", "projectId": "%s", "task": "generate", "status": "%s",
				             "durationMs": %s, "totalTokensIn": %d, "totalTokensOut": %d, "repairRounds": %d,
				             "errorCode": null, "warningCount": 0}}
				""".formatted(eventId, status, Instant.now(), job, user, project, status,
				durationMs == null ? "null" : durationMs, tokensIn, tokensOut, repairRounds);
	}

	/** Numbers as the numeric(18, 8) columns hold them. */
	private static BigDecimal dec(String value) {
		return new BigDecimal(value).setScale(8, RoundingMode.UNNECESSARY);
	}
}
