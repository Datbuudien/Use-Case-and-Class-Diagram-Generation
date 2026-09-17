package com.umlcollab.project.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;

class ProjectRoleTest {

	@Test
	void ordersRolesFromViewerToOwner() {
		assertThat(ProjectRole.OWNER.atLeast(ProjectRole.EDITOR)).isTrue();
		assertThat(ProjectRole.EDITOR.atLeast(ProjectRole.EDITOR)).isTrue();
		assertThat(ProjectRole.VIEWER.atLeast(ProjectRole.EDITOR)).isFalse();
	}

	@Test
	void keepsTheStrongerOfTwoRoles() {
		assertThat(ProjectRole.strongest(ProjectRole.EDITOR, ProjectRole.VIEWER)).isEqualTo(ProjectRole.EDITOR);
		assertThat(ProjectRole.strongest(ProjectRole.VIEWER, ProjectRole.OWNER)).isEqualTo(ProjectRole.OWNER);
		assertThat(ProjectRole.strongest(ProjectRole.VIEWER, ProjectRole.VIEWER)).isEqualTo(ProjectRole.VIEWER);
	}

	@Test
	void speaksLowerCaseOnTheWire() {
		assertThat(ProjectRole.OWNER.api()).isEqualTo("owner");
		assertThat(ProjectRole.fromApi("editor")).isEqualTo(ProjectRole.EDITOR);
		assertThat(ProjectRole.fromApi(" Viewer ")).isEqualTo(ProjectRole.VIEWER);
		assertThatThrownBy(() -> ProjectRole.fromApi("admin")).isInstanceOf(IllegalArgumentException.class);
	}
}
