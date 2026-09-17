package com.umlcollab.auth.application;

import com.umlcollab.auth.config.AppProperties;
import com.umlcollab.auth.domain.Role;
import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.domain.UserRepository;
import java.time.Clock;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationArguments;
import org.springframework.boot.ApplicationRunner;
import org.springframework.stereotype.Component;
import org.springframework.transaction.annotation.Transactional;

/**
 * Accounts listed in ADMIN_EMAILS become admins at start-up (registration does the same for new accounts).
 * Removing an email from the list does not take the role away: that is a deliberate admin decision.
 */
@Component
class AdminEmailSynchronizer implements ApplicationRunner {

	private static final Logger log = LoggerFactory.getLogger(AdminEmailSynchronizer.class);

	private final UserRepository users;
	private final AppProperties properties;
	private final Clock clock;

	AdminEmailSynchronizer(UserRepository users, AppProperties properties, Clock clock) {
		this.users = users;
		this.properties = properties;
		this.clock = clock;
	}

	@Override
	@Transactional
	public void run(ApplicationArguments args) {
		Set<String> adminEmails = properties.normalizedAdminEmails();
		if (adminEmails.isEmpty()) {
			return;
		}
		for (UserAccount user : users.findByEmailIn(adminEmails)) {
			if (user.role() != Role.ADMIN) {
				user.changeRole(Role.ADMIN, clock.instant());
				users.save(user);
				log.info("Promoted account {} to ADMIN (listed in ADMIN_EMAILS)", user.id());
			}
		}
	}
}
