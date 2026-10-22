package com.umlcollab.stats.api;

import com.umlcollab.stats.api.dto.StatsDtos.QuotaResponse;
import com.umlcollab.stats.api.dto.StatsDtos.UsageResponse;
import com.umlcollab.stats.application.QuotaService;
import com.umlcollab.stats.application.UsageReportService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.Parameter;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.time.LocalDate;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/stats/me")
@Tag(name = "my usage", description = "The caller's own AI usage and quota")
class MyStatsController {

	private final UsageReportService reports;
	private final QuotaService quota;

	MyStatsController(UsageReportService reports, QuotaService quota) {
		this.reports = reports;
		this.quota = quota;
	}

	@Operation(summary = "My AI usage per day, week or month",
			description = "Every period of the range is listed, those without calls as zeros. Without from/to: "
					+ "the last 30 days, 12 weeks or 12 months up to today (Asia/Ho_Chi_Minh).")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Usage per period and in total"),
			@ApiResponse(responseCode = "400", description = "Unknown granularity, from after to, or a range "
					+ "longer than the limit") })
	@GetMapping("/usage")
	UsageResponse usage(@AuthenticationPrincipal Jwt token,
			@Parameter(description = "day, week or month") @RequestParam(defaultValue = "day") String granularity,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to) {
		return UsageResponse
			.of(reports.userUsage(CurrentUser.id(token), ReportParams.granularity(granularity), from, to));
	}

	@Operation(summary = "My AI token quota today")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Used, limit and when it resets"),
			@ApiResponse(responseCode = "503", description = "The quota store cannot be read") })
	@GetMapping("/quota")
	QuotaResponse quota(@AuthenticationPrincipal Jwt token) {
		return QuotaResponse.of(quota.status(CurrentUser.id(token)));
	}
}
