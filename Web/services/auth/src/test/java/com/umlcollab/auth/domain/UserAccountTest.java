package com.umlcollab.auth.domain;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.time.Instant;
import org.junit.jupiter.api.Test;

class UserAccountTest {

	private static final Instant CREATED = Instant.parse("2026-09-18T08:00:00Z");

	@Test
	void storesTheEmailTrimmedAndLowerCased() {
		UserAccount user = account("  Nguyen.Van.A@UML.local \t");

		assertThat(user.email()).isEqualTo("nguyen.van.a@uml.local");
		assertThat(UserAccount.normalizeEmail("A@B.C")).isEqualTo("a@b.c");
	}

	@Test
	void trimsTheDisplayNameAndStartsAsAUser() {
		UserAccount user = new UserAccount("member@uml.local", "hash", "  Nguyễn Văn A  ", Role.USER, CREATED);

		assertThat(user.displayName()).isEqualTo("Nguyễn Văn A");
		assertThat(user.role()).isEqualTo(Role.USER);
		assertThat(user.createdAt()).isEqualTo(user.updatedAt());
	}

	@Test
	void touchesTheAccountOnlyWhenTheRoleReallyChanges() {
		UserAccount user = account("member@uml.local");
		Instant later = CREATED.plus(Duration.ofHours(2));

		user.changeRole(Role.USER, later);
		assertThat(user.updatedAt()).isEqualTo(CREATED);

		user.changeRole(Role.ADMIN, later);
		assertThat(user.role()).isEqualTo(Role.ADMIN);
		assertThat(user.updatedAt()).isEqualTo(later);
	}

	private static UserAccount account(String email) {
		return new UserAccount(email, "hash", "Member", Role.USER, CREATED);
	}
}
