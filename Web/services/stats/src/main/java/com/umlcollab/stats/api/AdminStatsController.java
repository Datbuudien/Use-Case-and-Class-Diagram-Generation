package com.umlcollab.stats.api;

import com.umlcollab.stats.api.dto.StatsDtos.AccountEmailRequest;
import com.umlcollab.stats.api.dto.StatsDtos.AdminUsersResponse;
import com.umlcollab.stats.api.dto.StatsDtos.EmailQuotaLimitRequest;
import com.umlcollab.stats.api.dto.StatsDtos.OverviewResponse;
import com.umlcollab.stats.api.dto.StatsDtos.QuotaLimitRequest;
import com.umlcollab.stats.api.dto.StatsDtos.QuotaLimitsResponse;
import com.umlcollab.stats.api.dto.StatsDtos.QuotaResponse;
import com.umlcollab.stats.application.AdminUserService;
import com.umlcollab.stats.application.QuotaService;
import com.umlcollab.stats.application.QuotaService.Limits;
import com.umlcollab.stats.application.UsageReportService;
import com.umlcollab.stats.application.UsageReportService.Overview;
import com.umlcollab.stats.domain.AccountDirectory;
import com.umlcollab.stats.domain.AccountDirectory.Account;
import com.umlcollab.stats.domain.UsageReportRepository.UserUsage;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import java.time.LocalDate;
import java.util.UUID;
import org.springframework.format.annotation.DateTimeFormat;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/** Everything under /stats/admin needs the ADMIN role (SecurityConfig, and the gateway before it). */
@RestController
@RequestMapping("/stats/admin")
@Tag(name = "admin", description = "Platform-wide usage and per-user quota limits (ADMIN)")
class AdminStatsController {

	private final UsageReportService reports;
	private final QuotaService quota;
	private final AccountDirectory accounts;
	private final AdminUserService users;

	AdminStatsController(UsageReportService reports, QuotaService quota, AccountDirectory accounts,
			AdminUserService users) {
		this.reports = reports;
		this.quota = quota;
		this.accounts = accounts;
		this.users = users;
	}

	@Operation(summary = "Every account, with its usage in the range and its daily limit",
			description = "Most tokens first, then by email; q filters by part of the email. Without from/to: the "
					+ "last 30 days. When the auth service is down only accounts with usage are listed (named=false).")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "One page of accounts"),
			@ApiResponse(responseCode = "400", description = "Bad range, page or size"),
			@ApiResponse(responseCode = "403", description = "Not an administrator"),
			@ApiResponse(responseCode = "503", description = "The quota store cannot be read") })
	@GetMapping("/users")
	AdminUsersResponse users(
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to,
			@RequestParam(required = false) @Size(max = 320) String q,
			@RequestParam(defaultValue = "0") @Min(0) int page,
			@RequestParam(defaultValue = "20") @Min(1) @Max(AdminUserService.MAX_PAGE_SIZE) int size) {
		return AdminUsersResponse.of(users.page(from, to, q, page, size));
	}

	@Operation(summary = "Usage of the whole platform",
			description = "Totals, top users, error/repair/fallback/cache-hit rates and latency p50/p95 per model, "
					+ "computed with percentile_cont when asked. Without from/to: the last 30 days.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The overview"),
			@ApiResponse(responseCode = "400", description = "from after to, or a range longer than the limit"),
			@ApiResponse(responseCode = "403", description = "Not an administrator") })
	@GetMapping("/overview")
	OverviewResponse overview(
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate from,
			@RequestParam(required = false) @DateTimeFormat(iso = DateTimeFormat.ISO.DATE) LocalDate to) {
		Overview overview = reports.overview(from, to);
		return OverviewResponse.of(overview,
				accounts.emails(overview.topUsers().stream().map(UserUsage::userId).toList()));
	}

	@Operation(summary = "The default daily token limit and every user with a limit of their own")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Default and per-user limits"),
			@ApiResponse(responseCode = "403", description = "Not an administrator"),
			@ApiResponse(responseCode = "503", description = "The quota store cannot be read") })
	@GetMapping("/quotas")
	QuotaLimitsResponse limits() {
		Limits limits = quota.limits();
		return QuotaLimitsResponse.of(limits, accounts.emails(limits.overrides().keySet()));
	}

	@Operation(summary = "One user's quota today")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Used, limit and whether it is their own"),
			@ApiResponse(responseCode = "403", description = "Not an administrator"),
			@ApiResponse(responseCode = "503", description = "The quota store cannot be read") })
	@GetMapping("/quotas/{userId}")
	QuotaResponse userQuota(@PathVariable UUID userId) {
		return QuotaResponse.of(quota.status(userId));
	}

	@Operation(summary = "Give one user a daily token limit of their own",
			description = "Takes effect on the user's next request to the AI service; 0 blocks new AI jobs.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The user's quota with the new limit"),
			@ApiResponse(responseCode = "400", description = "Missing, negative or absurdly large limit"),
			@ApiResponse(responseCode = "403", description = "Not an administrator"),
			@ApiResponse(responseCode = "503", description = "The quota store cannot be written") })
	@PutMapping("/quotas/{userId}")
	QuotaResponse setLimit(@AuthenticationPrincipal Jwt token, @PathVariable UUID userId,
			@Valid @RequestBody QuotaLimitRequest request) {
		return QuotaResponse.of(quota.setLimit(CurrentUser.id(token), userId, request.dailyTokenLimit()));
	}

	@Operation(summary = "Put one user back on the default daily token limit")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The user's quota with the default limit"),
			@ApiResponse(responseCode = "403", description = "Not an administrator"),
			@ApiResponse(responseCode = "503", description = "The quota store cannot be written") })
	@DeleteMapping("/quotas/{userId}")
	QuotaResponse clearLimit(@AuthenticationPrincipal Jwt token, @PathVariable UUID userId) {
		return QuotaResponse.of(quota.clearLimit(CurrentUser.id(token), userId));
	}

	// Setting and resetting by email: what an administrator knows a person by. The account is looked up on every
	// call, so there is no separate lookup step.

	@Operation(summary = "Give the user of an email a daily token limit of their own",
			description = "Takes effect on the user's next request to the AI service; 0 blocks new AI jobs.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The user's quota with the new limit"),
			@ApiResponse(responseCode = "400", description = "Invalid email, or a missing, negative or absurd limit"),
			@ApiResponse(responseCode = "403", description = "Not an administrator"),
			@ApiResponse(responseCode = "404", description = "No account has this email"),
			@ApiResponse(responseCode = "503", description = "The auth service or the quota store cannot be reached") })
	@PutMapping("/quota")
	QuotaResponse setLimitByEmail(@AuthenticationPrincipal Jwt token,
			@Valid @RequestBody EmailQuotaLimitRequest request) {
		Account account = accounts.byEmail(request.email());
		return QuotaResponse.of(quota.setLimit(CurrentUser.id(token), account.id(), request.dailyTokenLimit()),
				account.email());
	}

	@Operation(summary = "Put the user of an email back on the default daily token limit")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The user's quota with the default limit"),
			@ApiResponse(responseCode = "403", description = "Not an administrator"),
			@ApiResponse(responseCode = "404", description = "No account has this email"),
			@ApiResponse(responseCode = "503", description = "The auth service or the quota store cannot be reached") })
	@PostMapping("/quota/reset")
	QuotaResponse clearLimitByEmail(@AuthenticationPrincipal Jwt token, @Valid @RequestBody AccountEmailRequest request) {
		Account account = accounts.byEmail(request.email());
		return QuotaResponse.of(quota.clearLimit(CurrentUser.id(token), account.id()), account.email());
	}
}
