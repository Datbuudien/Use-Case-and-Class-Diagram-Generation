package com.umlcollab.project.domain;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.Arrays;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.CsvSource;

/**
 * The permission matrix, written out once more as a table of expectations. Changing who may do what has to be a
 * deliberate edit in two places, and adding an action without deciding its row fails the last test here.
 */
class ProjectActionTest {

	@ParameterizedTest(name = "{0} may {1}: {2}")
	@CsvSource({
			"VIEWER, READ,               true",
			"VIEWER, OPEN_COLLAB,        true",
			"VIEWER, RENAME,             false",
			"VIEWER, MANAGE_SNAPSHOTS,   false",
			"VIEWER, MANAGE_SHARE_LINKS, false",
			"VIEWER, MANAGE_MEMBERS,     false",
			"VIEWER, DELETE,             false",
			"EDITOR, READ,               true",
			"EDITOR, OPEN_COLLAB,        true",
			"EDITOR, RENAME,             true",
			"EDITOR, MANAGE_SNAPSHOTS,   true",
			"EDITOR, MANAGE_SHARE_LINKS, false",
			"EDITOR, MANAGE_MEMBERS,     false",
			"EDITOR, DELETE,             false",
			"OWNER,  READ,               true",
			"OWNER,  OPEN_COLLAB,        true",
			"OWNER,  RENAME,             true",
			"OWNER,  MANAGE_SNAPSHOTS,   true",
			"OWNER,  MANAGE_SHARE_LINKS, true",
			"OWNER,  MANAGE_MEMBERS,     true",
			"OWNER,  DELETE,             true" })
	void matchesThePermissionMatrix(ProjectRole role, ProjectAction action, boolean allowed) {
		assertThat(action.allowedFor(role)).isEqualTo(allowed);
	}

	@Test
	void everyActionHasARowInTheTableAbove() {
		assertThat(Arrays.stream(ProjectAction.values()).map(Enum::name))
				.containsExactlyInAnyOrder("READ", "OPEN_COLLAB", "RENAME", "MANAGE_SNAPSHOTS",
						"MANAGE_SHARE_LINKS", "MANAGE_MEMBERS", "DELETE");
	}
}
