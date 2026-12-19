package com.umlcollab.auth.application;

import com.umlcollab.auth.domain.AuthExceptions.UserNotFoundException;
import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.domain.UserRepository;
import java.util.Collection;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.UUID;
import org.springframework.data.domain.PageRequest;
import org.springframework.data.domain.Sort;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Turns the account ids the other services keep into the emails people know each other by, and an email back into an
 * id (an administrator sets a quota by email). Only the other services ask, through the internal API.
 */
@Service
public class AccountDirectory {

	/** One lookup names at most this many accounts: a member list or a page of the admin dashboard. */
	public static final int MAX_LOOKUP = 500;

	/**
	 * The whole directory is handed out at most this big: the admin page lists every account, which a thesis-sized
	 * platform keeps in the hundreds. Past it the list is cut, by email order.
	 */
	public static final int MAX_DIRECTORY = 10_000;

	private final UserRepository users;

	AccountDirectory(UserRepository users) {
		this.users = users;
	}

	@Transactional(readOnly = true)
	public UserAccount byEmail(String email) {
		return users.findByEmail(UserAccount.normalizeEmail(email)).orElseThrow(UserNotFoundException::new);
	}

	/** Every account, by email, up to {@link #MAX_DIRECTORY}. */
	@Transactional(readOnly = true)
	public List<UserAccount> everyone() {
		return users.findAll(PageRequest.of(0, MAX_DIRECTORY, Sort.by("email"))).getContent();
	}

	/** The accounts that still exist among `ids`; an unknown id is simply left out. */
	@Transactional(readOnly = true)
	public List<UserAccount> byIds(Collection<UUID> ids) {
		return users.findAllById(new LinkedHashSet<>(ids));
	}
}
