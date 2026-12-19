package com.umlcollab.stats.application;

import com.umlcollab.stats.domain.AccountDirectory;
import com.umlcollab.stats.domain.AccountDirectory.Account;
import com.umlcollab.stats.domain.DateRange;
import com.umlcollab.stats.domain.Granularity;
import com.umlcollab.stats.domain.UsageReportRepository;
import com.umlcollab.stats.domain.UsageReportRepository.UserUsage;
import com.umlcollab.stats.domain.UsageTotals;
import java.time.LocalDate;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import org.springframework.stereotype.Service;

/**
 * Every account of the platform for the admin page, with what it spent in a range and the daily limit it is held to:
 * the accounts come from the auth service, the figures from here. Those who spent most come first, then the rest by
 * email. When the auth service cannot be reached, only the accounts with usage are listed, without emails.
 *
 * <p>The whole list is put together in memory for each page: the platform has hundreds of accounts, not millions.
 */
@Service
public class AdminUserService {

	public static final int MAX_PAGE_SIZE = 100;

	private static final Comparator<UserRow> ORDER = Comparator
		.comparingLong((UserRow row) -> row.totals().tokensIn() + row.totals().tokensOut())
		.reversed()
		.thenComparing(Comparator.comparingLong((UserRow row) -> row.totals().requests()).reversed())
		.thenComparing(UserRow::email, Comparator.nullsLast(Comparator.naturalOrder()))
		.thenComparing(UserRow::userId);

	private final UsageReportRepository usage;
	private final AccountDirectory accounts;
	private final QuotaService quota;
	private final ReportPeriods periods;

	AdminUserService(UsageReportRepository usage, AccountDirectory accounts, QuotaService quota,
			ReportPeriods periods) {
		this.usage = usage;
		this.accounts = accounts;
		this.quota = quota;
		this.periods = periods;
	}

	/**
	 * @param query part of an email, case ignored; blank lists everybody
	 * @param page counted from 0
	 */
	public UserPage page(LocalDate from, LocalDate to, String query, int page, int size) {
		DateRange range = periods.resolve(Granularity.DAY, from, to);
		Map<UUID, UsageTotals> spent = new LinkedHashMap<>();
		for (UserUsage user : usage.topUsers(range, Integer.MAX_VALUE)) {
			spent.put(user.userId(), user.totals());
		}
		Optional<List<Account>> everyone = accounts.everyone();
		Map<UUID, String> emails = new LinkedHashMap<>();
		everyone.ifPresent(list -> list.forEach(account -> emails.put(account.id(), account.email())));
		// Accounts with usage that the directory does not know (deleted since) stay listed, without an email.
		spent.keySet().forEach(id -> emails.putIfAbsent(id, null));

		QuotaService.Limits limits = quota.limits();
		String needle = query == null ? "" : query.trim().toLowerCase(Locale.ROOT);
		List<UserRow> rows = emails.entrySet()
			.stream()
			.filter(entry -> needle.isEmpty()
					|| (entry.getValue() != null && entry.getValue().toLowerCase(Locale.ROOT).contains(needle)))
			.map(entry -> {
				Long own = limits.overrides().get(entry.getKey());
				return new UserRow(entry.getKey(), entry.getValue(),
						spent.getOrDefault(entry.getKey(), UsageTotals.ZERO), own != null ? own : limits.defaultLimit(),
						own != null);
			})
			.sorted(ORDER)
			.toList();
		int start = (int) Math.min((long) page * size, rows.size());
		int end = Math.min(start + size, rows.size());
		return new UserPage(range, page, size, rows.size(), everyone.isPresent(), rows.subList(start, end));
	}

	/** @param named false when the auth service could not be asked: then only accounts with usage are listed */
	public record UserPage(DateRange range, int page, int size, int total, boolean named, List<UserRow> users) {
	}

	/** @param email null when the auth service could not name the account */
	public record UserRow(UUID userId, String email, UsageTotals totals, long limit, boolean overridden) {
	}
}
