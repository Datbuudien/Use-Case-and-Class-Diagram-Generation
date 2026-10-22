package com.umlcollab.stats.api.dto;

import com.umlcollab.stats.application.QuotaService;
import com.umlcollab.stats.application.QuotaService.Limits;
import com.umlcollab.stats.application.QuotaService.QuotaStatus;
import com.umlcollab.stats.application.UsageReportService.Overview;
import com.umlcollab.stats.application.UsageReportService.Point;
import com.umlcollab.stats.application.UsageReportService.ProjectUsageReport;
import com.umlcollab.stats.application.UsageReportService.UsageReport;
import com.umlcollab.stats.domain.CallStats;
import com.umlcollab.stats.domain.JobCounts;
import com.umlcollab.stats.domain.UsageReportRepository.UserUsage;
import com.umlcollab.stats.domain.UsageTotals;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotNull;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.LocalDate;
import java.util.List;
import java.util.UUID;

/**
 * Request and response bodies. Days are ISO dates in the zone the response names (Asia/Ho_Chi_Minh), instants are
 * UTC; token counts leave out calls answered from LiteLLM's cache. Rates are fractions between 0 and 1, null when
 * there was nothing to divide by.
 */
public final class StatsDtos {

	private StatsDtos() {
	}

	public record TotalsResponse(long requests, long tokensIn, long tokensOut, BigDecimal costUsd,
			BigDecimal notionalCostUsd, long errors) {

		static TotalsResponse of(UsageTotals t) {
			return new TotalsResponse(t.requests(), t.tokensIn(), t.tokensOut(), t.costUsd(), t.notionalCostUsd(),
					t.errors());
		}
	}

	/** One period of a usage chart, named by its first day. */
	public record UsagePointResponse(LocalDate period, long requests, long tokensIn, long tokensOut,
			BigDecimal costUsd, BigDecimal notionalCostUsd, long errors) {

		static UsagePointResponse of(Point p) {
			UsageTotals t = p.totals();
			return new UsagePointResponse(p.period(), t.requests(), t.tokensIn(), t.tokensOut(), t.costUsd(),
					t.notionalCostUsd(), t.errors());
		}
	}

	public record UsageResponse(String granularity, LocalDate from, LocalDate to, String zone, TotalsResponse totals,
			List<UsagePointResponse> points) {

		public static UsageResponse of(UsageReport r) {
			return new UsageResponse(r.granularity().wire(), r.range().from(), r.range().to(), r.zone().getId(),
					TotalsResponse.of(r.totals()), r.points().stream().map(UsagePointResponse::of).toList());
		}
	}

	public record UserUsageResponse(UUID userId, long requests, long tokensIn, long tokensOut, BigDecimal costUsd,
			BigDecimal notionalCostUsd, long errors) {

		static UserUsageResponse of(UserUsage u) {
			UsageTotals t = u.totals();
			return new UserUsageResponse(u.userId(), t.requests(), t.tokensIn(), t.tokensOut(), t.costUsd(),
					t.notionalCostUsd(), t.errors());
		}
	}

	/** @param byUser the members who used the AI features in the period, most tokens first */
	public record ProjectUsageResponse(UUID projectId, String granularity, LocalDate from, LocalDate to, String zone,
			TotalsResponse totals, List<UsagePointResponse> points, List<UserUsageResponse> byUser) {

		public static ProjectUsageResponse of(ProjectUsageReport r) {
			UsageResponse usage = UsageResponse.of(r.usage());
			return new ProjectUsageResponse(r.projectId(), usage.granularity(), usage.from(), usage.to(),
					usage.zone(), usage.totals(), usage.points(),
					r.byUser().stream().map(UserUsageResponse::of).toList());
		}
	}

	/**
	 * @param remaining tokens left today
	 * @param overridden an administrator set this user's limit; otherwise it is the default
	 * @param resetsAt the next midnight in Vietnam, when today's counter stops counting
	 */
	public record QuotaResponse(UUID userId, long used, long limit, long remaining, long defaultLimit,
			boolean overridden, Instant resetsAt) {

		public static QuotaResponse of(QuotaStatus s) {
			return new QuotaResponse(s.userId(), s.used(), s.limit(), s.remaining(), s.defaultLimit(), s.overridden(),
					s.resetsAt());
		}
	}

	/** @param dailyTokenLimit tokens in + out per day; 0 stops the user from starting AI jobs */
	public record QuotaLimitRequest(@NotNull @Min(0) @Max(QuotaService.MAX_DAILY_TOKENS) Long dailyTokenLimit) {
	}

	public record QuotaLimitResponse(UUID userId, long dailyTokenLimit) {
	}

	public record QuotaLimitsResponse(long defaultLimit, List<QuotaLimitResponse> overrides) {

		public static QuotaLimitsResponse of(Limits limits) {
			return new QuotaLimitsResponse(limits.defaultLimit(),
					limits.overrides()
						.entrySet()
						.stream()
						.map(e -> new QuotaLimitResponse(e.getKey(), e.getValue()))
						.toList());
		}
	}

	/**
	 * Model calls of the period, for one model or ({@code model} null) for all of them.
	 *
	 * @param errorRate calls that ended in error or timeout, of all calls
	 * @param repairRate calls of a repair round, of all calls
	 * @param fallbackRate calls answered by the fallback model, of all calls
	 * @param cacheHitRate calls answered from LiteLLM's cache, of all calls
	 * @param latencySamples calls the percentiles are computed from: answered (status ok), not from the cache
	 * @param latencyP50Ms median latency, {@code percentile_cont(0.5)}
	 * @param latencyP95Ms {@code percentile_cont(0.95)}
	 */
	public record CallStatsResponse(String model, long calls, long tokensIn, long tokensOut, Double errorRate,
			Double repairRate, Double fallbackRate, Double cacheHitRate, long latencySamples, Double latencyP50Ms,
			Double latencyP95Ms) {

		static CallStatsResponse of(CallStats c) {
			return new CallStatsResponse(c.model(), c.calls(), c.tokensIn(), c.tokensOut(),
					ratio(c.errors(), c.calls()), ratio(c.repairs(), c.calls()), ratio(c.fallbacks(), c.calls()),
					ratio(c.cacheHits(), c.calls()), c.latencySamples(), c.latencyP50Ms(), c.latencyP95Ms());
		}
	}

	/**
	 * @param failureRate failed jobs, of the jobs that ended
	 * @param repairedRate jobs that needed at least one repair round, of the jobs that ended
	 */
	public record JobsResponse(long finished, long succeeded, long failed, long cancelled, long repaired,
			Double failureRate, Double repairedRate) {

		static JobsResponse of(JobCounts j) {
			return new JobsResponse(j.finished(), j.succeeded(), j.failed(), j.cancelled(), j.repaired(),
					ratio(j.failed(), j.finished()), ratio(j.repaired(), j.finished()));
		}
	}

	public record OverviewTotalsResponse(long requests, long tokensIn, long tokensOut, BigDecimal costUsd,
			BigDecimal notionalCostUsd, long errors, long activeUsers) {
	}

	public record OverviewResponse(LocalDate from, LocalDate to, String zone, OverviewTotalsResponse totals,
			CallStatsResponse allModels, List<CallStatsResponse> byModel, List<UserUsageResponse> topUsers,
			JobsResponse jobs) {

		public static OverviewResponse of(Overview o) {
			UsageTotals t = o.totals();
			return new OverviewResponse(o.range().from(), o.range().to(), o.zone().getId(),
					new OverviewTotalsResponse(t.requests(), t.tokensIn(), t.tokensOut(), t.costUsd(),
							t.notionalCostUsd(), t.errors(), o.activeUsers()),
					CallStatsResponse.of(o.allModels()), o.byModel().stream().map(CallStatsResponse::of).toList(),
					o.topUsers().stream().map(UserUsageResponse::of).toList(), JobsResponse.of(o.jobs()));
		}
	}

	private static Double ratio(long part, long whole) {
		return whole == 0 ? null : (double) part / whole;
	}
}
