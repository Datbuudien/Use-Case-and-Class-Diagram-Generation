package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/** Membership: promoting, removing, leaving — and the rule that a project always keeps an owner. */
class MemberApiIT extends ApiTestBase {

	@Test
	void ownerPromotesAViewerToEditor() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, member, "viewer");

		Response promoted = http.patchJson(memberPath(projectId, member), Map.of("role", "editor"), owner.headers());

		assertThat(promoted.status()).isEqualTo(200);
		assertThat(promoted.text("role")).isEqualTo("editor");
		assertThat(http.patchJson("/projects/" + projectId, Map.of("name", "Renamed"), member.headers()).status())
				.isEqualTo(200);
	}

	@Test
	void ownerRemovesAMemberWhoThenLosesTheProject() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, member, "editor");

		assertThat(http.delete(memberPath(projectId, member), owner.headers()).status()).isEqualTo(204);

		assertThat(http.get("/projects/" + projectId, member.headers()).status()).isEqualTo(404);
	}

	@Test
	void aMemberMayLeaveByRemovingThemselves() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, member, "editor");

		assertThat(http.delete(memberPath(projectId, member), member.headers()).status()).isEqualTo(204);

		assertThat(http.get("/projects/" + projectId, member.headers()).status()).isEqualTo(404);
		assertThat(http.get("/projects/" + projectId, owner.headers()).json().path("members").size()).isEqualTo(1);
	}

	@Test
	void anEditorCannotRemoveSomebodyElse() {
		TestUser owner = newUser();
		TestUser editor = newUser();
		TestUser viewer = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, editor, "editor");
		addMember(owner, projectId, viewer, "viewer");

		assertThat(http.delete(memberPath(projectId, viewer), editor.headers()).status()).isEqualTo(403);
	}

	@Test
	void theLastOwnerCanNeitherLeaveNorBeDemoted() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");

		Response leaving = http.delete(memberPath(projectId, owner), owner.headers());
		Response demoted = http.patchJson(memberPath(projectId, owner), Map.of("role", "editor"), owner.headers());

		assertThat(leaving.status()).isEqualTo(400);
		assertThat(leaving.problemCode()).isEqualTo("invalid-request");
		assertThat(demoted.status()).isEqualTo(400);
		assertThat(demoted.problemCode()).isEqualTo("invalid-request");
	}

	@Test
	void afterHandingTheProjectToACoOwnerTheFirstOwnerMayLeave() {
		TestUser owner = newUser();
		TestUser second = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, second, "editor");

		assertThat(http.patchJson(memberPath(projectId, second), Map.of("role", "owner"), owner.headers()).status())
				.isEqualTo(200);
		assertThat(http.delete(memberPath(projectId, owner), owner.headers()).status()).isEqualTo(204);

		Response detail = http.get("/projects/" + projectId, second.headers());
		assertThat(detail.text("role")).isEqualTo("owner");
		// The pointer shown as "the owner" follows the membership table.
		assertThat(detail.text("ownerId")).isEqualTo(second.id().toString());
	}

	@Test
	void reportsAnUnknownMemberAsMissing() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");

		Response response = http.patchJson("/projects/" + projectId + "/members/" + UUID.randomUUID(),
				Map.of("role", "editor"), owner.headers());

		assertThat(response.status()).isEqualTo(404);
		assertThat(response.problemCode()).isEqualTo("not-found");
	}

	@Test
	void refusesARoleThatDoesNotExist() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");

		Response response = http.patchJson(memberPath(projectId, owner), Map.of("role", "admin"), owner.headers());

		assertThat(response.status()).isEqualTo(400);
		assertThat(response.problemCode()).isEqualTo("validation");
	}

	private static String memberPath(UUID projectId, TestUser user) {
		return "/projects/" + projectId + "/members/" + user.id();
	}
}
