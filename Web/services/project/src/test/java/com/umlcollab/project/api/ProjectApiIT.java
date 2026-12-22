package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.FakeAuthServer;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.time.Instant;
import java.time.temporal.ChronoUnit;
import java.util.Map;
import java.util.UUID;
import java.util.stream.StreamSupport;
import org.junit.jupiter.api.Test;

/** Projects end to end: creating, reading, renaming and deleting them, and who is allowed to do which. */
class ProjectApiIT extends ApiTestBase {

	@Test
	void createsAProjectOwnedByItsCreator() {
		TestUser owner = newUser();

		Response created = http.postJson("/projects", Map.of("name", "  Hệ thống bán vé  "), owner.headers());

		assertThat(created.status()).isEqualTo(201);
		assertThat(created.text("name")).isEqualTo("Hệ thống bán vé");
		assertThat(created.text("role")).isEqualTo("owner");
		assertThat(created.text("visibility")).isEqualTo("private");
		assertThat(created.text("ownerId")).isEqualTo(owner.id().toString());
		// Timestamps are ISO-8601, not epoch numbers: the web app parses them as dates.
		assertThat(Instant.parse(created.text("createdAt"))).isNotNull();
	}

	@Test
	void listsOwnAndSharedProjectsWithTheMostRecentChangeFirst() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID first = createProject(owner, "First");
		UUID second = createProject(owner, "Second");

		assertThat(ids(http.get("/projects", owner.headers()))).containsExactly(second.toString(), first.toString());

		http.patchJson("/projects/" + first, Map.of("name", "First, renamed"), owner.headers());
		assertThat(ids(http.get("/projects", owner.headers()))).containsExactly(first.toString(), second.toString());

		addMember(owner, first, member, "viewer");
		Response shared = http.get("/projects", member.headers());
		assertThat(ids(shared)).containsExactly(first.toString());
		assertThat(shared.json().get(0).path("role").asString()).isEqualTo("viewer");
	}

	@Test
	void countsAnEditOfTheDiagramsAsAChangeOfTheProject() {
		TestUser owner = newUser();
		UUID first = createProject(owner, "First");
		UUID second = createProject(owner, "Second");
		Instant edited = Instant.now().plusSeconds(3600).truncatedTo(ChronoUnit.SECONDS);
		collab.documentEditedAt(first, edited);
		// Older than the project itself: the later of the two dates wins.
		collab.documentEditedAt(second, edited.minusSeconds(86_400));

		Response list = http.get("/projects", owner.headers());

		assertThat(ids(list)).containsExactly(first.toString(), second.toString());
		assertThat(Instant.parse(list.json().get(0).path("updatedAt").asString())).isEqualTo(edited);
		assertThat(Instant.parse(list.json().get(1).path("updatedAt").asString())).isAfter(edited.minusSeconds(86_400));
	}

	@Test
	void stillListsProjectsWhenTheCollaborationServiceIsDown() {
		TestUser owner = newUser();
		UUID project = createProject(owner, "First");
		collab.breakDown();

		Response list = http.get("/projects", owner.headers());

		assertThat(list.status()).isEqualTo(200);
		assertThat(ids(list)).containsExactly(project.toString());
	}

	@Test
	void showsTheMembersOfAProject() {
		TestUser owner = newUser();
		TestUser editor = newUser();
		UUID projectId = createProject(owner, "Shared");
		addMember(owner, projectId, editor, "editor");

		Response detail = http.get("/projects/" + projectId, editor.headers());

		assertThat(detail.status()).isEqualTo(200);
		assertThat(detail.text("role")).isEqualTo("editor");
		assertThat(detail.json().path("members").size()).isEqualTo(2);
		assertThat(StreamSupport.stream(detail.json().path("members").spliterator(), false)
				.map(member -> member.path("userId").asString() + ":" + member.path("role").asString()))
				.containsExactlyInAnyOrder(owner.id() + ":owner", editor.id() + ":editor");
		// Members are named by email, which the auth service knows.
		assertThat(StreamSupport.stream(detail.json().path("members").spliterator(), false)
				.map(member -> member.path("email").asString()))
				.containsExactlyInAnyOrder(FakeAuthServer.emailOf(owner.id()), FakeAuthServer.emailOf(editor.id()));
	}

	@Test
	void stillListsTheMembersWhenTheAuthServiceCannotNameThem() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Offline names");
		auth.breakDown();

		Response detail = http.get("/projects/" + projectId, owner.headers());

		assertThat(detail.status()).isEqualTo(200);
		assertThat(detail.json().path("members").get(0).path("userId").asString()).isEqualTo(owner.id().toString());
		assertThat(detail.json().path("members").get(0).path("email").isNull()).isTrue();
	}

	@Test
	void letsAnEditorRenameButNotManageTheProject() {
		TestUser owner = newUser();
		TestUser editor = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, editor, "editor");

		assertThat(http.patchJson("/projects/" + projectId, Map.of("name", "Renamed"), editor.headers()).status())
				.isEqualTo(200);

		Response deleted = http.delete("/projects/" + projectId, editor.headers());
		assertThat(deleted.status()).isEqualTo(403);
		assertThat(deleted.problemCode()).isEqualTo("forbidden");
		assertThat(http.postJson("/projects/" + projectId + "/share-links", Map.of("role", "viewer"),
				editor.headers()).status()).isEqualTo(403);
		assertThat(http.patchJson("/projects/" + projectId + "/members/" + owner.id(), Map.of("role", "viewer"),
				editor.headers()).status()).isEqualTo(403);
	}

	@Test
	void letsAViewerReadOnly() {
		TestUser owner = newUser();
		TestUser viewer = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, viewer, "viewer");

		assertThat(http.get("/projects/" + projectId, viewer.headers()).status()).isEqualTo(200);
		assertThat(http.patchJson("/projects/" + projectId, Map.of("name", "Nope"), viewer.headers()).status())
				.isEqualTo(403);
		assertThat(http.delete("/projects/" + projectId, viewer.headers()).status()).isEqualTo(403);
	}

	@Test
	void hidesProjectsTheCallerIsNotAMemberOf() {
		TestUser owner = newUser();
		TestUser stranger = newUser();
		UUID projectId = createProject(owner, "Private");

		Response hidden = http.get("/projects/" + projectId, stranger.headers());
		Response missing = http.get("/projects/" + UUID.randomUUID(), stranger.headers());

		assertThat(hidden.status()).isEqualTo(404);
		assertThat(hidden.problemCode()).isEqualTo("not-found");
		assertThat(missing.status()).isEqualTo(404);
		assertThat(hidden.text("detail")).isEqualTo(missing.text("detail"));
	}

	@Test
	void deletedProjectsAnswerLikeMissingOnes() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Temporary");

		assertThat(http.delete("/projects/" + projectId, owner.headers()).status()).isEqualTo(204);

		assertThat(http.get("/projects/" + projectId, owner.headers()).status()).isEqualTo(404);
		assertThat(ids(http.get("/projects", owner.headers()))).doesNotContain(projectId.toString());
		assertThat(http.delete("/projects/" + projectId, owner.headers()).status()).isEqualTo(404);
	}

	@Test
	void refusesNamesThatAreBlankOrTooLong() {
		TestUser owner = newUser();

		Response blank = http.postJson("/projects", Map.of("name", "   "), owner.headers());
		Response tooLong = http.postJson("/projects", Map.of("name", "x".repeat(121)), owner.headers());

		assertThat(blank.status()).isEqualTo(400);
		assertThat(blank.problemCode()).isEqualTo("validation");
		assertThat(blank.json().path("errors").get(0).path("field").asString()).isEqualTo("name");
		assertThat(tooLong.status()).isEqualTo(400);
	}

	@Test
	void refusesTokensThisApiIsNotMeantFor() {
		TestUser user = newUser();
		UUID projectId = createProject(user, "Draft");

		assertThat(http.get("/projects/" + projectId, Map.of()).status()).isEqualTo(401);
		assertThat(http.get("/projects/" + projectId,
				Map.of("Authorization", "Bearer " + auth.collabAudienceToken(user.id()))).status()).isEqualTo(401);
		assertThat(http.get("/projects/" + projectId,
				Map.of("Authorization", "Bearer " + auth.expiredAccessToken(user.id()))).status()).isEqualTo(401);
	}

	@Test
	void refusesAnIdThatIsNotAUuid() {
		TestUser user = newUser();

		Response response = http.get("/projects/not-a-uuid", user.headers());

		assertThat(response.status()).isEqualTo(400);
		assertThat(response.problemCode()).isEqualTo("validation");
	}

	private static Iterable<String> ids(Response response) {
		assertThat(response.status()).isEqualTo(200);
		return StreamSupport.stream(response.json().spliterator(), false)
				.map(project -> project.path("id").asString())
				.toList();
	}
}
