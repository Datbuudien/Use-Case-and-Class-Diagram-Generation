package com.umlcollab.project.domain;

import static org.assertj.core.api.Assertions.assertThat;

import java.time.Duration;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class ProjectTest {

	private static final Instant CREATED = Instant.parse("2026-09-18T10:00:00Z");
	private static final Instant LATER = CREATED.plus(Duration.ofHours(1));

	@Test
	void startsPrivateAndOwnedByItsCreator() {
		UUID owner = UUID.randomUUID();

		Project project = new Project("  Hệ thống bán vé  ", owner, CREATED);

		assertThat(project.name()).isEqualTo("Hệ thống bán vé");
		assertThat(project.ownerId()).isEqualTo(owner);
		assertThat(project.visibility()).isEqualTo(Visibility.PRIVATE);
		assertThat(project.isDeleted()).isFalse();
		assertThat(project.createdAt()).isEqualTo(CREATED);
		assertThat(project.updatedAt()).isEqualTo(CREATED);
	}

	@Test
	void renamingTouchesTheProjectOnlyWhenTheNameReallyChanges() {
		Project project = new Project("Draft", UUID.randomUUID(), CREATED);

		project.rename("  Draft  ", LATER);
		assertThat(project.updatedAt()).isEqualTo(CREATED);

		project.rename("Final", LATER);
		assertThat(project.name()).isEqualTo("Final");
		assertThat(project.updatedAt()).isEqualTo(LATER);
	}

	@Test
	void deletingTwiceKeepsTheFirstTimestamp() {
		Project project = new Project("Draft", UUID.randomUUID(), CREATED);

		project.softDelete(LATER);
		project.softDelete(LATER.plus(Duration.ofHours(1)));

		assertThat(project.deletedAt()).isEqualTo(LATER);
		assertThat(project.isDeleted()).isTrue();
	}

	@Test
	void followsItsShareLinksWithTheVisibilityLabel() {
		Project project = new Project("Draft", UUID.randomUUID(), CREATED);

		project.setVisibility(Visibility.LINK, LATER);
		assertThat(project.visibility()).isEqualTo(Visibility.LINK);
		assertThat(project.updatedAt()).isEqualTo(LATER);

		project.setVisibility(Visibility.PRIVATE, LATER.plus(Duration.ofHours(1)));
		assertThat(project.visibility()).isEqualTo(Visibility.PRIVATE);
	}

	@Test
	void movesTheOwnerPointerToAnotherAccount() {
		Project project = new Project("Draft", UUID.randomUUID(), CREATED);
		UUID second = UUID.randomUUID();

		project.changeOwner(second, LATER);

		assertThat(project.ownerId()).isEqualTo(second);
		assertThat(project.updatedAt()).isEqualTo(LATER);
	}
}
