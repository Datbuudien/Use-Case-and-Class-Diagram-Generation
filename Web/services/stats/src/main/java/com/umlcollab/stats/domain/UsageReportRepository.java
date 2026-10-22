package com.umlcollab.stats.domain;

import java.time.LocalDate;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** The read side: every report is computed when it is asked for, from the tables the events fill. */
public interface UsageReportRepository {

	/** One user's totals per period, only periods with calls. */
	Map<LocalDate, UsageTotals> userUsage(UUID userId, DateRange range, Granularity granularity);

	/** The totals of every call made on one project, per period, only periods with calls. */
	Map<LocalDate, UsageTotals> projectUsage(UUID projectId, DateRange range, Granularity granularity);

	/** Who used the project's AI features in the range, most tokens first. */
	List<UserUsage> projectUsageByUser(UUID projectId, DateRange range);

	UsageTotals totals(DateRange range);

	/** Users with at least one call in the range. */
	long activeUsers(DateRange range);

	/** The heaviest users of the range by tokens, then by calls. */
	List<UserUsage> topUsers(DateRange range, int limit);

	/** All calls of the range first ({@code model} null), then one entry per model, the busiest first. */
	List<CallStats> callStats(DateRange range);

	JobCounts jobCounts(DateRange range);

	record UserUsage(UUID userId, UsageTotals totals) {
	}
}
