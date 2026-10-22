package com.umlcollab.stats.infra.db;

import com.umlcollab.stats.domain.JobEventRecord;
import com.umlcollab.stats.domain.UsageRecord;
import com.umlcollab.stats.domain.UsageRepository;
import java.time.Instant;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneOffset;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/** Plain SQL: the writes are upserts, and the reads to come (percentiles) are native queries anyway. */
@Repository
class JdbcUsageRepository implements UsageRepository {

	private final JdbcClient jdbc;

	JdbcUsageRepository(JdbcClient jdbc) {
		this.jdbc = jdbc;
	}

	@Override
	public boolean insertUsage(UsageRecord u) {
		return jdbc.sql("""
				INSERT INTO stats.usage_events (event_id, occurred_at, user_id, project_id, job_id, step, attempt,
				    requested_model, model, tokens_in, tokens_out, cost_usd, notional_cost_usd, latency_ms, status,
				    outcome, cache_hit, fallback, error_code)
				VALUES (:eventId, :occurredAt, :userId, :projectId, :jobId, :step, :attempt, :requestedModel, :model,
				    :tokensIn, :tokensOut, :costUsd, :notionalCostUsd, :latencyMs, :status, :outcome, :cacheHit,
				    :fallback, :errorCode)
				ON CONFLICT (event_id) DO NOTHING""")
			.param("eventId", u.eventId())
			.param("occurredAt", utc(u.occurredAt()))
			.param("userId", u.userId())
			.param("projectId", u.projectId())
			.param("jobId", u.jobId())
			.param("step", u.step())
			.param("attempt", u.attempt())
			.param("requestedModel", u.requestedModel())
			.param("model", u.model())
			.param("tokensIn", u.tokensIn())
			.param("tokensOut", u.tokensOut())
			.param("costUsd", u.costUsd())
			.param("notionalCostUsd", u.notionalCostUsd())
			.param("latencyMs", u.latencyMs())
			.param("status", u.status().wire())
			.param("outcome", u.outcome())
			.param("cacheHit", u.cacheHit())
			.param("fallback", u.fallback())
			.param("errorCode", u.errorCode())
			.update() == 1;
	}

	@Override
	public void addToDaily(LocalDate day, UsageRecord u) {
		jdbc.sql("""
				INSERT INTO stats.usage_daily AS d (day, user_id, model, requests, tokens_in, tokens_out, cost_usd,
				    notional_cost_usd, errors)
				VALUES (:day, :userId, :model, 1, :tokensIn, :tokensOut, :costUsd, :notionalCostUsd, :errors)
				ON CONFLICT (day, user_id, model) DO UPDATE SET
				    requests = d.requests + 1,
				    tokens_in = d.tokens_in + EXCLUDED.tokens_in,
				    tokens_out = d.tokens_out + EXCLUDED.tokens_out,
				    cost_usd = d.cost_usd + EXCLUDED.cost_usd,
				    notional_cost_usd = d.notional_cost_usd + EXCLUDED.notional_cost_usd,
				    errors = d.errors + EXCLUDED.errors""")
			.param("day", day)
			.param("userId", u.userId())
			.param("model", u.model())
			.param("tokensIn", u.chargedTokensIn())
			.param("tokensOut", u.chargedTokensOut())
			.param("costUsd", u.costUsd())
			.param("notionalCostUsd", u.notionalCostUsd())
			.param("errors", u.failed() ? 1 : 0)
			.update();
	}

	@Override
	public boolean insertJobEvent(JobEventRecord j) {
		return jdbc.sql("""
				INSERT INTO stats.job_events (event_id, type, occurred_at, job_id, user_id, project_id, task, status,
				    duration_ms, total_tokens_in, total_tokens_out, repair_rounds, error_code, warning_count)
				VALUES (:eventId, :type, :occurredAt, :jobId, :userId, :projectId, :task, :status, :durationMs,
				    :totalTokensIn, :totalTokensOut, :repairRounds, :errorCode, :warningCount)
				ON CONFLICT (event_id) DO NOTHING""")
			.param("eventId", j.eventId())
			.param("type", j.type())
			.param("occurredAt", utc(j.occurredAt()))
			.param("jobId", j.jobId())
			.param("userId", j.userId())
			.param("projectId", j.projectId())
			.param("task", j.task())
			.param("status", j.status())
			.param("durationMs", j.durationMs())
			.param("totalTokensIn", j.totalTokensIn())
			.param("totalTokensOut", j.totalTokensOut())
			.param("repairRounds", j.repairRounds())
			.param("errorCode", j.errorCode())
			.param("warningCount", j.warningCount())
			.update() == 1;
	}

	/** The JDBC driver binds OffsetDateTime to timestamptz; it has no mapping for Instant. */
	private static OffsetDateTime utc(Instant instant) {
		return instant.atOffset(ZoneOffset.UTC);
	}
}
