package com.umlcollab.stats.infra.amqp;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.umlcollab.stats.domain.JobEventRecord;
import com.umlcollab.stats.domain.UsageRecord;
import com.umlcollab.stats.domain.UsageStatus;
import java.math.BigDecimal;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.UUID;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.Arguments;
import org.junit.jupiter.params.provider.CsvSource;
import org.junit.jupiter.params.provider.MethodSource;

/** The envelope as the AI service writes it (services/ai/app/usage/events.py and meter.py). */
class EventReaderTest {

	private static final String EVENT_ID = "7b0f2d0e-3c4a-4f39-9a51-0d0c1f6f1a01";
	private static final String USER_ID = "11111111-1111-4111-8111-111111111111";
	private static final String PROJECT_ID = "22222222-2222-4222-8222-222222222222";
	private static final String JOB_ID = "33333333-3333-4333-8333-333333333333";

	private final EventReader reader = new EventReader();

	@Test
	void readsAUsageEventAsTheAiServicePublishesIt() {
		IncomingEvent event = reader.read(bytes(usageJson("\"costUsd\": 1.2e-05")));

		assertThat(event).isInstanceOf(IncomingEvent.Usage.class);
		UsageRecord usage = ((IncomingEvent.Usage) event).usage();
		assertThat(usage.eventId()).isEqualTo(UUID.fromString(EVENT_ID));
		assertThat(usage.occurredAt()).isEqualTo(Instant.parse("2026-10-22T08:30:12.345Z"));
		assertThat(usage.userId()).isEqualTo(UUID.fromString(USER_ID));
		assertThat(usage.projectId()).isEqualTo(UUID.fromString(PROJECT_ID));
		assertThat(usage.jobId()).isEqualTo(UUID.fromString(JOB_ID));
		assertThat(usage.step()).isEqualTo("class");
		assertThat(usage.attempt()).isEqualTo(1);
		assertThat(usage.requestedModel()).isEqualTo("uml-default");
		assertThat(usage.model()).isEqualTo("uml-ollama");
		assertThat(usage.tokensIn()).isEqualTo(1830);
		assertThat(usage.tokensOut()).isEqualTo(1422);
		// Exactly as written, not the nearest double.
		assertThat(usage.costUsd()).isEqualByComparingTo(new BigDecimal("0.000012"));
		assertThat(usage.notionalCostUsd()).isEqualByComparingTo(new BigDecimal("0.0041"));
		assertThat(usage.latencyMs()).isEqualTo(48210);
		assertThat(usage.status()).isEqualTo(UsageStatus.OK);
		assertThat(usage.outcome()).isEqualTo("repair");
		assertThat(usage.cacheHit()).isFalse();
		assertThat(usage.fallback()).isTrue();
		assertThat(usage.errorCode()).isEqualTo("output.schema");
	}

	@Test
	void acceptsAnEventWithoutTheFieldsAddedLater() {
		String json = usageJson("\"costUsd\": 0.0")
			.replace("\"outcome\": \"repair\",", "")
			.replace("\"fallback\": true,", "")
			.replace("\"errorCode\": \"output.schema\"", "\"errorCode\": null");

		UsageRecord usage = ((IncomingEvent.Usage) reader.read(bytes(json))).usage();

		assertThat(usage.outcome()).isNull();
		assertThat(usage.fallback()).isFalse();
		assertThat(usage.errorCode()).isNull();
	}

	@Test
	void ignoresFieldsItDoesNotKnow() {
		String json = usageJson("\"costUsd\": 0.0").replace("\"step\":", "\"somethingNew\": {\"a\": 1}, \"step\":");

		assertThat(reader.read(bytes(json))).isInstanceOf(IncomingEvent.Usage.class);
	}

	@Test
	void readsAJobEvent() {
		String json = """
				{"eventId": "%s", "type": "ai.job.failed", "version": 1, "occurredAt": "2026-10-22T08:31:00.000Z",
				 "payload": {"jobId": "%s", "userId": "%s", "projectId": "%s", "task": "generate", "status": "failed",
				             "durationMs": 90500, "totalTokensIn": 4100, "totalTokensOut": 2900, "repairRounds": 2,
				             "errorCode": "repair-exhausted", "warningCount": 0}}
				""".formatted(EVENT_ID, JOB_ID, USER_ID, PROJECT_ID);

		JobEventRecord job = ((IncomingEvent.Job) reader.read(bytes(json))).job();

		assertThat(job.type()).isEqualTo("ai.job.failed");
		assertThat(job.jobId()).isEqualTo(UUID.fromString(JOB_ID));
		assertThat(job.task()).isEqualTo("generate");
		assertThat(job.status()).isEqualTo("failed");
		assertThat(job.durationMs()).isEqualTo(90_500L);
		assertThat(job.totalTokensIn()).isEqualTo(4100);
		assertThat(job.totalTokensOut()).isEqualTo(2900);
		assertThat(job.repairRounds()).isEqualTo(2);
		assertThat(job.errorCode()).isEqualTo("repair-exhausted");
		assertThat(job.warningCount()).isZero();
	}

	@Test
	void aQueuedJobHasNoDurationYet() {
		String json = """
				{"eventId": "%s", "type": "ai.job.queued", "version": 1, "occurredAt": "2026-10-22T08:31:00Z",
				 "payload": {"jobId": "%s", "userId": "%s", "projectId": "%s", "task": "edit", "status": "queued",
				             "durationMs": null, "totalTokensIn": 0, "totalTokensOut": 0, "repairRounds": 0,
				             "errorCode": null, "warningCount": 0}}
				""".formatted(EVENT_ID, JOB_ID, USER_ID, PROJECT_ID);

		assertThat(((IncomingEvent.Job) reader.read(bytes(json))).job().durationMs()).isNull();
	}

	@ParameterizedTest
	@CsvSource({ "usage.something-new", "ai.job.retried", "project.deleted" })
	void recognisesButDoesNotCountOtherTypes(String type) {
		String json = """
				{"eventId": "%s", "type": "%s", "version": 1, "occurredAt": "2026-10-22T08:31:00Z", "payload": {}}
				""".formatted(EVENT_ID, type);

		assertThat(reader.read(bytes(json))).isEqualTo(new IncomingEvent.Unknown(UUID.fromString(EVENT_ID), type));
	}

	@Test
	void rejectsABodyThatIsNotJson() {
		assertThatThrownBy(() -> reader.read(bytes("{\"eventId\": "))).isInstanceOf(InvalidEventException.class)
			.hasMessage("body is not JSON");
		assertThatThrownBy(() -> reader.read(bytes("[1, 2]"))).isInstanceOf(InvalidEventException.class)
			.hasMessage("body is not a JSON object");
		assertThatThrownBy(() -> reader.read(new byte[0])).isInstanceOf(InvalidEventException.class);
	}

	/** Each case: a field as {@link #usageJson} writes it, what it is replaced with, the expected complaint. */
	static Stream<Arguments> malformedUsage() {
		return Stream.of(
				Arguments.of("\"eventId\": \"" + EVENT_ID + "\",", "", "eventId is missing"),
				Arguments.of("\"eventId\": \"" + EVENT_ID + "\",", "\"eventId\": \"not-a-uuid\",",
						"eventId must be a UUID"),
				Arguments.of("\"version\": 1,", "\"version\": 2,", "unsupported version 2"),
				Arguments.of("\"occurredAt\": \"2026-10-22T08:30:12.345Z\",", "\"occurredAt\": \"22/10/2026 08:30\",",
						"occurredAt must be an ISO-8601 instant"),
				Arguments.of("\"userId\": \"" + USER_ID + "\",", "", "payload.userId is missing"),
				Arguments.of("\"tokensIn\": 1830,", "\"tokensIn\": -5,", "payload.tokensIn must be a non-negative integer"),
				Arguments.of("\"tokensOut\": 1422,", "\"tokensOut\": 12.5,",
						"payload.tokensOut must be a non-negative integer"),
				Arguments.of("\"latencyMs\": 48210,", "", "payload.latencyMs is missing"),
				Arguments.of("\"model\": \"uml-ollama\",", "\"model\": \"  \",", "payload.model is missing"),
				Arguments.of("\"status\": \"ok\",", "\"status\": \"rejected\",",
						"payload.status is not ok, error or timeout"),
				Arguments.of("\"cacheHit\": false,", "\"cacheHit\": \"no\",", "payload.cacheHit must be a boolean"),
				Arguments.of("\"notionalCostUsd\": 0.0041,", "\"notionalCostUsd\": -0.01,",
						"payload.notionalCostUsd must be a non-negative number"));
	}

	@ParameterizedTest(name = "{2}")
	@MethodSource("malformedUsage")
	void rejectsAnIncompleteOrMalformedUsageEvent(String field, String replacement, String expectedMessage) {
		String original = usageJson("\"costUsd\": 0.0");
		assertThat(original).contains(field);
		String json = original.replace(field, replacement);

		assertThatThrownBy(() -> reader.read(bytes(json))).isInstanceOf(InvalidEventException.class)
			.hasMessage(expectedMessage);
	}

	@Test
	void rejectsAJobEventWithoutItsJob() {
		String json = """
				{"eventId": "%s", "type": "ai.job.succeeded", "version": 1, "occurredAt": "2026-10-22T08:31:00Z",
				 "payload": {"userId": "%s", "projectId": "%s", "task": "generate", "status": "succeeded",
				             "totalTokensIn": 1, "totalTokensOut": 1, "repairRounds": 0}}
				""".formatted(EVENT_ID, USER_ID, PROJECT_ID);

		assertThatThrownBy(() -> reader.read(bytes(json))).isInstanceOf(InvalidEventException.class)
			.hasMessage("payload.jobId is missing");
	}

	@Test
	void rejectsAnEnvelopeWithoutPayload() {
		String json = """
				{"eventId": "%s", "type": "usage.recorded", "version": 1, "occurredAt": "2026-10-22T08:31:00Z"}
				""".formatted(EVENT_ID);

		assertThatThrownBy(() -> reader.read(bytes(json))).isInstanceOf(InvalidEventException.class)
			.hasMessage("payload must be an object");
	}

	private static String usageJson(String cost) {
		return """
				{"eventId": "%s", "type": "usage.recorded", "version": 1, "occurredAt": "2026-10-22T08:30:12.345Z",
				 "payload": {"userId": "%s", "projectId": "%s", "jobId": "%s", "step": "class", "attempt": 1,
				             "requestedModel": "uml-default", "model": "uml-ollama", "tokensIn": 1830, "tokensOut": 1422,
				             %s, "notionalCostUsd": 0.0041, "latencyMs": 48210, "status": "ok",
				             "cacheHit": false, "outcome": "repair", "fallback": true, "errorCode": "output.schema"}}
				""".formatted(EVENT_ID, USER_ID, PROJECT_ID, JOB_ID, cost);
	}

	private static byte[] bytes(String json) {
		return json.getBytes(StandardCharsets.UTF_8);
	}
}
