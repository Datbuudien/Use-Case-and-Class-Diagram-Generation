package com.umlcollab.project.application;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.lenient;
import static org.mockito.Mockito.when;

import com.umlcollab.project.application.ProjectAccessService.ProjectAccess;
import com.umlcollab.project.domain.Project;
import com.umlcollab.project.domain.ProjectAction;
import com.umlcollab.project.domain.ProjectExceptions.ForbiddenException;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import com.umlcollab.project.domain.ProjectMember;
import com.umlcollab.project.domain.ProjectMemberRepository;
import com.umlcollab.project.domain.ProjectRepository;
import com.umlcollab.project.domain.ProjectRole;
import java.time.Instant;
import java.util.Optional;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.extension.ExtendWith;
import org.mockito.Mock;
import org.mockito.junit.jupiter.MockitoExtension;

/** The gate itself: what a caller gets when the project, the membership or the role is missing. */
@ExtendWith(MockitoExtension.class)
class ProjectAccessServiceTest {

	private static final Instant NOW = Instant.parse("2026-09-18T10:00:00Z");
	private static final UUID USER = UUID.randomUUID();

	@Mock
	private ProjectRepository projects;

	@Mock
	private ProjectMemberRepository members;

	private ProjectAccessService access;

	private Project project;

	@BeforeEach
	void setUp() {
		access = new ProjectAccessService(projects, members);
		project = new Project("Draft", USER, NOW);
	}

	@Test
	void handsBackTheProjectAndTheRoleOfTheCaller() {
		givenProject();
		givenMember(ProjectRole.EDITOR);

		ProjectAccess granted = access.require(project.id(), USER, ProjectAction.RENAME);

		assertThat(granted.project()).isSameAs(project);
		assertThat(granted.role()).isEqualTo(ProjectRole.EDITOR);
	}

	@Test
	void refusesAnActionTheRoleIsTooWeakFor() {
		givenProject();
		givenMember(ProjectRole.VIEWER);

		assertThatThrownBy(() -> access.require(project.id(), USER, ProjectAction.RENAME))
				.isInstanceOf(ForbiddenException.class)
				.hasMessageContaining("editor");
	}

	/** A stranger must not be able to tell an existing project from one that never was: both are 404. */
	@Test
	void answersLikeAMissingProjectWhenTheCallerIsNotAMember() {
		givenProject();
		lenient().when(members.findByIdProjectIdAndIdUserId(any(), any())).thenReturn(Optional.empty());

		assertThatThrownBy(() -> access.require(project.id(), USER, ProjectAction.READ))
				.isInstanceOf(NotFoundException.class);
	}

	@Test
	void treatsADeletedProjectAsMissing() {
		when(projects.findByIdAndDeletedAtIsNull(project.id())).thenReturn(Optional.empty());

		assertThatThrownBy(() -> access.require(project.id(), USER, ProjectAction.READ))
				.isInstanceOf(NotFoundException.class);
	}

	@Test
	void reportsTheRoleOnlyWhileTheProjectIsAlive() {
		givenProject();
		givenMember(ProjectRole.VIEWER);

		assertThat(access.roleOnLiveProject(project.id(), USER)).contains(ProjectRole.VIEWER);

		when(projects.findByIdAndDeletedAtIsNull(project.id())).thenReturn(Optional.empty());
		assertThat(access.roleOnLiveProject(project.id(), USER)).isEmpty();
	}

	private void givenProject() {
		when(projects.findByIdAndDeletedAtIsNull(project.id())).thenReturn(Optional.of(project));
	}

	private void givenMember(ProjectRole role) {
		when(members.findByIdProjectIdAndIdUserId(project.id(), USER))
				.thenReturn(Optional.of(new ProjectMember(project.id(), USER, role, NOW)));
	}
}
