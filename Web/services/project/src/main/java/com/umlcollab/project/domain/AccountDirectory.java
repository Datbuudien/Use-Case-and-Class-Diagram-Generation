package com.umlcollab.project.domain;

import java.util.Collection;
import java.util.Map;
import java.util.UUID;

/**
 * The emails members know each other by. This service only keeps account ids; the auth service says whose they are.
 */
public interface AccountDirectory {

	/**
	 * The emails of the accounts that still exist among {@code ids}. Empty when the auth service cannot be reached: a
	 * member list without emails is still a member list.
	 */
	Map<UUID, String> emails(Collection<UUID> ids);
}
