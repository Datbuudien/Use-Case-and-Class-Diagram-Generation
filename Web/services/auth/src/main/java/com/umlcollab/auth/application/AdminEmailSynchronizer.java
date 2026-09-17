package com.umlcollab.auth.application;

import com.umlcollab.auth.domain.Role;
import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.domain.UserRepository;
import com.umlcollab.auth.config.AppProperties;
import java.time.Clock;
import java.util.Set;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.transaction.annotation.Transactional;

/**
 * Accounts listed in ADMIN_EMAILS become admins at start-up (registration does the same for new accounts).
 * Removing an email from the list does not take the role away: that is a deliberate admin decision.
 */
@Configuration(proxyBeanMethods = false)
class AdminEmailSynchronizer {

	private static final Logger log = LoggerFactory.getLogger(AdminEmailSynchronizer.class);

	@Bean
	ApplicationRunner promoteAdmins(UserRepository users, AppProperties properties, Clock clock) {
		return args -> promote(users, properties.normalizedAdminEmails(), clock);
	}

	@Transactional
	void promote(UserRepository users, Set<String> adminEmails, Clock clock) {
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
