package com.umlcollab.stats.application;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.CallStats;
import com.umlcollab.stats.domain.DateRange;
import com.umlcollab.stats.domain.Granularity;
import com.umlcollab.stats.domain.JobCounts;
import com.umlcollab.stats.domain.ProjectMembership;
import com.umlcollab.stats.domain.StatsExceptions.NotFoundException;
import com.umlcollab.stats.domain.UsageReportRepository;
import com.umlcollab.stats.domain.UsageReportRepository.UserUsage;
import com.umlcollab.stats.domain.UsageTotals;
import java.time.LocalDate;
import java.time.ZoneId;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Usage reports for a user, a project and the administrators. Nothing is precomputed beyond the daily sums: rates
 * and latency percentiles are computed from the event rows when they are asked for.
 */
@Service
public class UsageReportService {

	private final UsageReportRepository repository;
	private final ProjectMembership membership;
	private final ReportPeriods periods;
	private final int topUsers;

	UsageReportService(UsageReportRepository repository, ProjectMembership membership, ReportPeriods periods,
			AppProperties properties) {
		this.repository = repository;
		this.membership = membership;
		this.periods = periods;
		this.topUsers = properties.report().topUsers();
	}

	@Transactional(readOnly = true)
	public UsageReport userUsage(UUID userId, Granularity granularity, LocalDate from, LocalDate to) {
		DateRange range = periods.resolve(granularity, from, to);
		return report(granularity, range, repository.userUsage(userId, range, granularity));
	}

	/**
	 * Every member of the project may see what the AI features cost on it, whoever made the calls. Anybody else is
	 * told the project does not exist, as the project service tells them.
	 *
	 * <p>Not one transaction: that would hold a database connection while the project service is asked.
	 */
	public ProjectUsageReport projectUsage(UUID callerId, UUID projectId, Granularity granularity, LocalDate from,
			LocalDate to) {
		DateRange range = periods.resolve(granularity, from, to);
		if (!membership.isMember(projectId, callerId)) {
			throw new NotFoundException("project");
		}
		return new ProjectUsageReport(projectId,
				report(granularity, range, repository.projectUsage(projectId, range, granularity)),
				repository.projectUsageByUser(projectId, range));
	}

	@Transactional(readOnly = true)
	public Overview overview(LocalDate from, LocalDate to) {
		DateRange range = periods.resolve(Granularity.DAY, from, to);
		List<CallStats> calls = repository.callStats(range);
		CallStats allModels = calls.stream()
			.filter(stats -> stats.model() == null)
			.findFirst()
			.orElse(new CallStats(null, 0, 0, 0, 0, 0, 0, 0, 0, null, null));
		return new Overview(range, periods.zone(), repository.totals(range), repository.activeUsers(range),
				allModels, calls.stream().filter(stats -> stats.model() != null).toList(),
				repository.topUsers(range, topUsers), repository.jobCounts(range));
	}

	/** Every period of the range, those without a single call as zeros, so a chart has no holes. */
	private UsageReport report(Granularity granularity, DateRange range, Map<LocalDate, UsageTotals> found) {
		List<Point> points = range.periods(granularity)
			.stream()
			.map(period -> new Point(period, found.getOrDefault(period, UsageTotals.ZERO)))
			.toList();
		UsageTotals totals = points.stream().map(Point::totals).reduce(UsageTotals.ZERO, UsageTotals::plus);
		return new UsageReport(granularity, range, periods.zone(), totals, points);
	}

	public record Point(LocalDate period, UsageTotals totals) {
	}

	public record UsageReport(Granularity granularity, DateRange range, ZoneId zone, UsageTotals totals,
			List<Point> points) {
	}

	public record ProjectUsageReport(UUID projectId, UsageReport usage, List<UserUsage> byUser) {
	}

	public record Overview(DateRange range, ZoneId zone, UsageTotals totals, long activeUsers, CallStats allModels,
			List<CallStats> byModel, List<UserUsage> topUsers, JobCounts jobs) {
	}
}
