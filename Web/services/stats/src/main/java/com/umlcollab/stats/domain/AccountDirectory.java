package com.umlcollab.stats.domain;

import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;

/**
 * Who an account is. This service only keeps account ids; people know each other by email, so the admin pages show
 * emails and an administrator sets a quota by typing one. The auth service answers.
 */
public interface AccountDirectory {

	/**
	 * The emails of the accounts that still exist among {@code ids}. Empty when the auth service cannot be reached:
	 * figures without names are still worth showing.
	 */
	Map<UUID, String> emails(Collection<UUID> ids);

	/** Every account, sorted by email; empty when the auth service cannot be reached. */
	Optional<List<Account>> everyone();

	/**
	 * The account of an email, compared case-insensitively; its email comes back as the auth service stores it.
	 * @throws StatsExceptions.NotFoundException when no account has this email
	 * @throws StatsExceptions.DependencyUnavailableException when the answer cannot be had
	 */
	Account byEmail(String email);

	record Account(UUID id, String email) {
	}
}
