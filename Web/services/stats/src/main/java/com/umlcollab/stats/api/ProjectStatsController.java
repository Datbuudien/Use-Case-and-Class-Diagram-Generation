package com.umlcollab.stats.api;

import com.umlcollab.stats.api.dto.StatsDtos.ProjectUsageResponse;
import com.umlcollab.stats.application.UsageReportService;
import com.umlcollab.stats.application.UsageReportService.ProjectUsageReport;
import com.umlcollab.stats.domain.AccountDirectory;
import com.umlcollab.stats.domain.UsageReportRepository.UserUsage;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.time.LocalDate;
import java.util.UUID;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/stats/projects/{projectId}")
@Tag(name = "project usage", description = "AI usage of one project, for its members")
class ProjectStatsController {

	private final UsageReportService reports;
	private final AccountDirectory accounts;

	ProjectStatsController(UsageReportService reports, AccountDirectory accounts) {
		this.reports = reports;
		this.accounts = accounts;
	}

	@Operation(summary = "AI usage of a project per day, week or month, and per member",
			description = "Open to every member of the project, whatever their role.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Usage per period, in total and per member"),
			@ApiResponse(responseCode = "400", description = "Unknown granularity or an invalid range"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member"),
			@ApiResponse(responseCode = "503", description = "Membership cannot be checked right now") })
	@GetMapping("/usage")
	ProjectUsageResponse usage(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@Parameter(description = "day, week or month") @RequestParam(defaultValue = "day") String granularity,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to) {
		ProjectUsageReport report = reports.projectUsage(CurrentUser.id(token), projectId,
				ReportParams.granularity(granularity), from, to);
		// The members name each other by email; the caller is one of them (checked above).
		return ProjectUsageResponse.of(report,
				accounts.emails(report.byUser().stream().map(UserUsage::userId).toList()));
	}
}
