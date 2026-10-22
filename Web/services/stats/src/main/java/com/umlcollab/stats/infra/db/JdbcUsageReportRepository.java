package com.umlcollab.stats.infra.db;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.CallStats;
import com.umlcollab.stats.domain.DateRange;
import com.umlcollab.stats.domain.Granularity;
import com.umlcollab.stats.domain.JobCounts;
import com.umlcollab.stats.domain.UsageReportRepository;
import com.umlcollab.stats.domain.UsageTotals;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDate;
import java.time.OffsetDateTime;
import java.time.ZoneId;
import java.time.ZoneOffset;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.jdbc.core.simple.JdbcClient;
import org.springframework.stereotype.Repository;

/**
 * Reports straight from SQL. Sums per user come from the daily table; anything about projects, rates or latency
 * comes from the event rows, which the daily table does not break down.
 *
 * <p>Event rows are cut by instant: a day of the range starts at midnight in the zone of the statistics, so a call at
 * 23:30 UTC belongs to the next Vietnamese day here exactly as it does in the daily table and in the quota.
 */
@Repository
class JdbcUsageReportRepository implements UsageReportRepository {

	/** The sums of {@link UsageTotals} over event rows, with the daily table's rules (KI-071). */
	private static final String EVENT_TOTALS = """
			count(*) AS requests,
			coalesce(sum(tokens_in) FILTER (WHERE NOT cache_hit), 0) AS tokens_in,
			coalesce(sum(tokens_out) FILTER (WHERE NOT cache_hit), 0) AS tokens_out,
			coalesce(sum(cost_usd), 0) AS cost_usd,
			coalesce(sum(notional_cost_usd), 0) AS notional_cost_usd,
			count(*) FILTER (WHERE status <> 'ok') AS errors""";

	private static final String DAILY_TOTALS = """
			coalesce(sum(requests), 0) AS requests,
			coalesce(sum(tokens_in), 0) AS tokens_in,
			coalesce(sum(tokens_out), 0) AS tokens_out,
			coalesce(sum(cost_usd), 0) AS cost_usd,
			coalesce(sum(notional_cost_usd), 0) AS notional_cost_usd,
			coalesce(sum(errors), 0) AS errors""";

	private final JdbcClient jdbc;
	private final ZoneId zone;

	JdbcUsageReportRepository(JdbcClient jdbc, AppProperties properties) {
		this.jdbc = jdbc;
		this.zone = properties.zone();
	}

	@Override
	public Map<LocalDate, UsageTotals> userUsage(UUID userId, DateRange range, Granularity granularity) {
		return jdbc.sql("""
				SELECT date_trunc(:unit, day::timestamp)::date AS period, %s
				FROM stats.usage_daily
				WHERE user_id = :userId AND day BETWEEN :from AND :to
				GROUP BY 1
				ORDER BY 1""".formatted(DAILY_TOTALS))
			.param("unit", granularity.wire())
			.param("userId", userId)
			.param("from", range.from())
			.param("to", range.to())
			.query(JdbcUsageReportRepository::periodRow)
			.list()
			.stream()
			.collect(LinkedHashMap::new, (map, row) -> map.put(row.period(), row.totals()), Map::putAll);
	}

	@Override
	public Map<LocalDate, UsageTotals> projectUsage(UUID projectId, DateRange range, Granularity granularity) {
		return jdbc.sql("""
				SELECT date_trunc(:unit, occurred_at AT TIME ZONE :zone)::date AS period, %s
				FROM stats.usage_events
				WHERE project_id = :projectId AND occurred_at >= :start AND occurred_at < :end
				GROUP BY 1
				ORDER BY 1""".formatted(EVENT_TOTALS))
			.param("unit", granularity.wire())
			.param("zone", zone.getId())
			.param("projectId", projectId)
			.param("start", start(range))
			.param("end", end(range))
			.query(JdbcUsageReportRepository::periodRow)
			.list()
			.stream()
			.collect(LinkedHashMap::new, (map, row) -> map.put(row.period(), row.totals()), Map::putAll);
	}

	@Override
	public List<UserUsage> projectUsageByUser(UUID projectId, DateRange range) {
		return jdbc.sql("""
				SELECT * FROM (
				    SELECT user_id, %s
				    FROM stats.usage_events
				    WHERE project_id = :projectId AND occurred_at >= :start AND occurred_at < :end
				    GROUP BY user_id) per_user
				ORDER BY tokens_in + tokens_out DESC, requests DESC, user_id""".formatted(EVENT_TOTALS))
			.param("projectId", projectId)
			.param("start", start(range))
			.param("end", end(range))
			.query((rs, n) -> new UserUsage(rs.getObject("user_id", UUID.class), totals(rs)))
			.list();
	}

	@Override
	public UsageTotals totals(DateRange range) {
		return jdbc.sql("SELECT %s FROM stats.usage_daily WHERE day BETWEEN :from AND :to".formatted(DAILY_TOTALS))
			.param("from", range.from())
			.param("to", range.to())
			.query((rs, n) -> totals(rs))
			.single();
	}

	@Override
	public long activeUsers(DateRange range) {
		return jdbc.sql("SELECT count(DISTINCT user_id) FROM stats.usage_daily WHERE day BETWEEN :from AND :to")
			.param("from", range.from())
			.param("to", range.to())
			.query(Long.class)
			.single();
	}

	@Override
	public List<UserUsage> topUsers(DateRange range, int limit) {
		return jdbc.sql("""
				SELECT * FROM (
				    SELECT user_id, %s
				    FROM stats.usage_daily
				    WHERE day BETWEEN :from AND :to
				    GROUP BY user_id) per_user
				ORDER BY tokens_in + tokens_out DESC, requests DESC, user_id
				LIMIT :limit""".formatted(DAILY_TOTALS))
			.param("from", range.from())
			.param("to", range.to())
			.param("limit", limit)
			.query((rs, n) -> new UserUsage(rs.getObject("user_id", UUID.class), totals(rs)))
			.list();
	}

	/**
	 * One pass over the event rows: {@code GROUPING SETS ((model), ())} yields a row per model plus the row of all
	 * calls together, which Postgres produces even when there is no call at all.
	 */
	@Override
	public List<CallStats> callStats(DateRange range) {
		return jdbc.sql("""
				SELECT model, GROUPING(model) = 1 AS all_models,
				    count(*) AS calls,
				    count(*) FILTER (WHERE status <> 'ok') AS errors,
				    count(*) FILTER (WHERE attempt > 0) AS repairs,
				    count(*) FILTER (WHERE fallback) AS fallbacks,
				    count(*) FILTER (WHERE cache_hit) AS cache_hits,
				    coalesce(sum(tokens_in) FILTER (WHERE NOT cache_hit), 0) AS tokens_in,
				    coalesce(sum(tokens_out) FILTER (WHERE NOT cache_hit), 0) AS tokens_out,
				    count(*) FILTER (WHERE status = 'ok' AND NOT cache_hit) AS latency_samples,
				    percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)
				        FILTER (WHERE status = 'ok' AND NOT cache_hit) AS latency_p50,
				    percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)
				        FILTER (WHERE status = 'ok' AND NOT cache_hit) AS latency_p95
				FROM stats.usage_events
				WHERE occurred_at >= :start AND occurred_at < :end
				GROUP BY GROUPING SETS ((model), ())
				ORDER BY all_models DESC, calls DESC, model""")
			.param("start", start(range))
			.param("end", end(range))
			.query((rs, n) -> new CallStats(rs.getBoolean("all_models") ? null : rs.getString("model"),
					rs.getLong("calls"), rs.getLong("errors"), rs.getLong("repairs"), rs.getLong("fallbacks"),
					rs.getLong("cache_hits"), rs.getLong("tokens_in"), rs.getLong("tokens_out"),
					rs.getLong("latency_samples"), rs.getObject("latency_p50", Double.class),
					rs.getObject("latency_p95", Double.class)))
			.list();
	}

	/** A job is counted by the event that ended it; a republished copy of that event does not count it twice. */
	@Override
	public JobCounts jobCounts(DateRange range) {
		return jdbc.sql("""
				SELECT count(DISTINCT job_id) FILTER (WHERE type = 'ai.job.succeeded') AS succeeded,
				    count(DISTINCT job_id) FILTER (WHERE type = 'ai.job.failed') AS failed,
				    count(DISTINCT job_id) FILTER (WHERE type = 'ai.job.cancelled') AS cancelled,
				    count(DISTINCT job_id) FILTER (WHERE repair_rounds > 0) AS repaired
				FROM stats.job_events
				WHERE type IN ('ai.job.succeeded', 'ai.job.failed', 'ai.job.cancelled')
				    AND occurred_at >= :start AND occurred_at < :end""")
			.param("start", start(range))
			.param("end", end(range))
			.query((rs, n) -> new JobCounts(rs.getLong("succeeded"), rs.getLong("failed"), rs.getLong("cancelled"),
					rs.getLong("repaired")))
			.single();
	}

	/** The JDBC driver binds OffsetDateTime to timestamptz; it has no mapping for Instant. */
	private OffsetDateTime start(DateRange range) {
		return range.start(zone).atOffset(ZoneOffset.UTC);
	}

	private OffsetDateTime end(DateRange range) {
		return range.end(zone).atOffset(ZoneOffset.UTC);
	}

	private static PeriodRow periodRow(ResultSet rs, int rowNum) throws SQLException {
		return new PeriodRow(rs.getObject("period", LocalDate.class), totals(rs));
	}

	private static UsageTotals totals(ResultSet rs) throws SQLException {
		return new UsageTotals(rs.getLong("requests"), rs.getLong("tokens_in"), rs.getLong("tokens_out"),
				rs.getBigDecimal("cost_usd"), rs.getBigDecimal("notional_cost_usd"), rs.getLong("errors"));
	}

	private record PeriodRow(LocalDate period, UsageTotals totals) {
	}
}
