package com.umlcollab.stats.infra.amqp;

import com.umlcollab.stats.domain.JobEventRecord;
import com.umlcollab.stats.domain.UsageRecord;
import com.umlcollab.stats.domain.UsageStatus;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.format.DateTimeParseException;
import java.util.Set;
import java.util.UUID;
import org.springframework.stereotype.Component;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.DeserializationFeature;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Reads the envelope `{eventId, type, version: 1, occurredAt, payload}` and the payload of the types this service
 * counts. Every field is checked by hand rather than left to data binding, so that a message is either complete or
 * rejected with the name of what is wrong — never stored with a silent zero. Fields nobody reads are ignored: the
 * publishers add fields (W7.3 added `outcome` and `fallback`) without a new version.
 */
@Component
class EventReader {

	static final String USAGE_RECORDED = "usage.recorded";
	static final String JOB_PREFIX = "ai.job.";
	static final Set<String> JOB_STATUSES = Set.of("queued", "running", "succeeded", "failed", "cancelled");

	private static final int SUPPORTED_VERSION = 1;

	// Floats as BigDecimal: a cost of 1.2e-05 USD arrives as written, not as the nearest double.
	private final JsonMapper json = JsonMapper.builder()
		.enable(DeserializationFeature.USE_BIG_DECIMAL_FOR_FLOATS)
		.build();

	IncomingEvent read(byte[] body) {
		JsonNode root;
		try {
			root = json.readTree(body);
		}
		catch (JacksonException e) {
			throw new InvalidEventException("body is not JSON", e);
		}
		if (root == null || !root.isObject()) {
			throw new InvalidEventException("body is not a JSON object");
		}
		Fields envelope = new Fields(root, "");
		UUID eventId = envelope.uuid("eventId");
		String type = envelope.text("type");
		int version = envelope.integer("version");
		if (version != SUPPORTED_VERSION) {
			throw new InvalidEventException("unsupported version " + version);
		}
		Instant occurredAt = envelope.instant("occurredAt");
		JsonNode payloadNode = root.get("payload");
		if (payloadNode == null || !payloadNode.isObject()) {
			throw new InvalidEventException("payload must be an object");
		}
		Fields payload = new Fields(payloadNode, "payload.");

		if (USAGE_RECORDED.equals(type)) {
			return new IncomingEvent.Usage(usage(eventId, occurredAt, payload));
		}
		if (type.startsWith(JOB_PREFIX) && JOB_STATUSES.contains(type.substring(JOB_PREFIX.length()))) {
			return new IncomingEvent.Job(job(eventId, type, occurredAt, payload));
		}
		return new IncomingEvent.Unknown(eventId, type);
	}

	private static UsageRecord usage(UUID eventId, Instant occurredAt, Fields p) {
		String status = p.text("status");
		return new UsageRecord(eventId, occurredAt, p.uuid("userId"), p.optionalUuid("projectId"),
				p.optionalUuid("jobId"), p.text("step"), p.integer("attempt"), p.optionalText("requestedModel"),
				p.text("model"), p.integer("tokensIn"), p.integer("tokensOut"), p.decimal("costUsd"),
				p.decimal("notionalCostUsd"), p.integer("latencyMs"),
				UsageStatus.fromWire(status)
					.orElseThrow(() -> new InvalidEventException("payload.status is not ok, error or timeout")),
				p.optionalText("outcome"), p.bool("cacheHit"), p.optionalBool("fallback", false),
				p.optionalText("errorCode"));
	}

	private static JobEventRecord job(UUID eventId, String type, Instant occurredAt, Fields p) {
		return new JobEventRecord(eventId, type, occurredAt, p.uuid("jobId"), p.uuid("userId"), p.uuid("projectId"),
				p.text("task"), p.text("status"), p.optionalLong("durationMs"), p.longValue("totalTokensIn"),
				p.longValue("totalTokensOut"), p.integer("repairRounds"), p.optionalText("errorCode"),
				p.optionalInteger("warningCount"));
	}

	/** Typed, checked access to the fields of one JSON object; `prefix` names the object in error messages. */
	private record Fields(JsonNode node, String prefix) {

		UUID uuid(String name) {
			return parseUuid(name, text(name));
		}

		UUID optionalUuid(String name) {
			String value = optionalText(name);
			return value == null ? null : parseUuid(name, value);
		}

		String text(String name) {
			String value = optionalText(name);
			if (value == null) {
				throw missing(name);
			}
			return value;
		}

		String optionalText(String name) {
			JsonNode value = present(name);
			if (value == null) {
				return null;
			}
			if (!value.isString()) {
				throw invalid(name, "a string");
			}
			String text = value.stringValue();
			return text.isBlank() ? null : text;
		}

		int integer(String name) {
			Integer value = optionalInteger(name);
			if (value == null) {
				throw missing(name);
			}
			return value;
		}

		Integer optionalInteger(String name) {
			JsonNode value = present(name);
			if (value == null) {
				return null;
			}
			if (!value.isIntegralNumber() || !value.canConvertToInt() || value.intValue() < 0) {
				throw invalid(name, "a non-negative integer");
			}
			return value.intValue();
		}

		long longValue(String name) {
			Long value = optionalLong(name);
			if (value == null) {
				throw missing(name);
			}
			return value;
		}

		Long optionalLong(String name) {
			JsonNode value = present(name);
			if (value == null) {
				return null;
			}
			if (!value.isIntegralNumber() || !value.canConvertToLong() || value.longValue() < 0) {
				throw invalid(name, "a non-negative integer");
			}
			return value.longValue();
		}

		BigDecimal decimal(String name) {
			JsonNode value = present(name);
			if (value == null) {
				throw missing(name);
			}
			if (!value.isNumber() || value.decimalValue().signum() < 0) {
				throw invalid(name, "a non-negative number");
			}
			return value.decimalValue();
		}

		boolean bool(String name) {
			JsonNode value = present(name);
			if (value == null) {
				throw missing(name);
			}
			return checkedBool(name, value);
		}

		boolean optionalBool(String name, boolean fallback) {
			JsonNode value = present(name);
			return value == null ? fallback : checkedBool(name, value);
		}

		Instant instant(String name) {
			String value = text(name);
			try {
				return Instant.parse(value);
			}
			catch (DateTimeParseException e) {
				throw invalid(name, "an ISO-8601 instant");
			}
		}

		/** The field, or null when it is absent or JSON null. */
		private JsonNode present(String name) {
			JsonNode value = node.get(name);
			return value == null || value.isNull() ? null : value;
		}

		private boolean checkedBool(String name, JsonNode value) {
			if (!value.isBoolean()) {
				throw invalid(name, "a boolean");
			}
			return value.booleanValue();
		}

		private UUID parseUuid(String name, String value) {
			try {
				return UUID.fromString(value);
			}
			catch (IllegalArgumentException e) {
				throw invalid(name, "a UUID");
			}
		}

		private InvalidEventException missing(String name) {
			return new InvalidEventException(prefix + name + " is missing");
		}

		private InvalidEventException invalid(String name, String expected) {
			return new InvalidEventException(prefix + name + " must be " + expected);
		}
	}
}
