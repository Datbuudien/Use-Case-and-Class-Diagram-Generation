package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.FakeAuthServer;
import com.umlcollab.project.support.FakeCollabServer;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.util.Collections;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/**
 * Snapshots are kept by the collaboration service; this service decides who may ask for them. What these tests are
 * really about is the order of the two: a caller who may not do something must be refused <em>here</em>, before the
 * question is passed on at all.
 */
class SnapshotApiIT extends ApiTestBase {

	private static final Map<String, Object> NAMED = Map.of("label", "Bản A", "note", "Trước buổi họp");

	@Test
	void aViewerSeesTheTreeAndPreviewsASnapshotButMayNotWriteRenameOrRestoreOne() {
		TestUser owner = newUser();
		TestUser viewer = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, viewer, "viewer");

		Response listed = http.get(snapshotsPath(projectId), viewer.headers());
		assertThat(listed.status()).isEqualTo(200);
		assertThat(listed.json().size()).isEqualTo(2);
		assertThat(listed.json().path(0).path("label").asString()).isEqualTo("Bản A");
		assertThat(listed.json().path(0).path("head").asBoolean()).isTrue();
		assertThat(listed.json().path(0).path("parentId").asString())
				.isEqualTo(FakeCollabServer.EXISTING_SNAPSHOT.toString());
		assertThat(listed.json().path(0).path("updatedAt").asString()).isNotBlank();
		assertThat(listed.json().path(1).path("id").asString()).isEqualTo(FakeCollabServer.EXISTING_SNAPSHOT.toString());
		assertThat(listed.json().path(1).path("reason").asString()).isEqualTo("before_ai");
		assertThat(listed.json().path(1).path("label").isNull()).isTrue();
		assertThat(listed.json().path(1).path("diagrams").size()).isEqualTo(2);

		Response preview = http.get(snapshotPath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), viewer.headers());
		assertThat(preview.status()).isEqualTo(200);
		assertThat(preview.json().path("ir").path("diagrams").path(0).path("ir").path("schemaVersion").asString())
				.isEqualTo("1.2");

		assertThat(http.postJson(snapshotsPath(projectId), NAMED, viewer.headers()).status()).isEqualTo(403);
		assertThat(http.postJson(overwritePath(projectId, FakeCollabServer.LATEST_MANUAL), NAMED, viewer.headers())
				.status()).isEqualTo(403);
		assertThat(http.patchJson(snapshotPath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), NAMED,
				viewer.headers()).status()).isEqualTo(403);
		assertThat(http.postJson(restorePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), noSave(),
				viewer.headers()).status()).isEqualTo(403);

		// Reading was proxied; the refusals never left this service.
		assertThat(collab.writes()).isEmpty();
	}

	@Test
	void anEditorTakesANamedSnapshotAndTheCallCarriesTheSharedTokenAndWhoAsked() {
		TestUser owner = newUser();
		TestUser editor = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, editor, "editor");

		Response created = http.postJson(snapshotsPath(projectId), Map.of("label", "  Bản A  ", "note", "Ghi chú"),
				editor.headers());

		assertThat(created.status()).isEqualTo(201);
		assertThat(created.text("id")).isEqualTo(FakeCollabServer.LATEST_MANUAL.toString());
		assertThat(created.text("reason")).isEqualTo("manual");
		assertThat(collab.calls()).singleElement().satisfies(call -> {
			assertThat(call.method()).isEqualTo("POST");
			assertThat(call.path()).isEqualTo("/internal/docs/" + projectId + "/snapshots");
			assertThat(call.internalToken()).isEqualTo(FakeAuthServer.INTERNAL_TOKEN);
			// The collaboration service records who took the snapshot; it may not take the caller on trust.
			assertThat(call.userId()).isEqualTo(editor.id().toString());
			assertThat(call.body().path("label").asString()).isEqualTo("Bản A");
			assertThat(call.body().path("note").asString()).isEqualTo("Ghi chú");
		});
	}

	@Test
	void aSnapshotNeedsANameOfAtMostEightyCharactersAndANoteOfAtMostFiveHundred() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");

		Response unnamed = http.post(snapshotsPath(projectId), owner.headers());
		Response blank = http.postJson(snapshotsPath(projectId), Map.of("label", " "), owner.headers());
		Response longName = http.postJson(snapshotsPath(projectId), Map.of("label", "x".repeat(81)), owner.headers());
		Response longNote = http.postJson(snapshotsPath(projectId), Map.of("label", "A", "note", "x".repeat(501)),
				owner.headers());

		for (Response refused : new Response[] { unnamed, blank, longName, longNote }) {
			assertThat(refused.status()).isEqualTo(400);
			assertThat(refused.problemCode()).isEqualTo("validation");
		}
		assertThat(collab.calls()).isEmpty();
	}

	@Test
	void overwritingTheNewestManualSnapshotIsPassedOnAndAnAutomaticOneIsAConflict() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");

		Response overwritten = http.postJson(overwritePath(projectId, FakeCollabServer.LATEST_MANUAL),
				Map.of("label", "Bản A (sửa)"), owner.headers());
		Response refused = http.postJson(overwritePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), Map.of(),
				owner.headers());

		assertThat(overwritten.status()).isEqualTo(200);
		assertThat(overwritten.text("id")).isEqualTo(FakeCollabServer.LATEST_MANUAL.toString());
		assertThat(collab.calls().getFirst().body().path("label").asString()).isEqualTo("Bản A (sửa)");
		// A missing name keeps the one the snapshot has: it is sent as null, not as an empty name.
		assertThat(collab.calls().getLast().body().path("label").isNull()).isTrue();
		assertThat(refused.status()).isEqualTo(409);
		assertThat(refused.problemCode()).isEqualTo("snapshot-not-overwritable");
		assertThat(refused.text("status")).isEqualTo("409");
	}

	@Test
	void renamingPassesTheNameAndNoteOn() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");

		Response renamed = http.patchJson(snapshotPath(projectId, FakeCollabServer.EXISTING_SNAPSHOT),
				Map.of("label", "Trước lượt AI đầu tiên"), owner.headers());

		assertThat(renamed.status()).isEqualTo(200);
		assertThat(collab.calls()).singleElement().satisfies(call -> {
			assertThat(call.method()).isEqualTo("POST");
			assertThat(call.path()).isEqualTo("/internal/docs/" + projectId + "/snapshots/"
					+ FakeCollabServer.EXISTING_SNAPSHOT + "/rename");
			assertThat(call.body().path("label").asString()).isEqualTo("Trước lượt AI đầu tiên");
		});
	}

	@Test
	void restoringSaysWhetherToKeepTheReplacedStateAndCannotBeAskedWithoutSaying() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");

		Response saved = http.postJson(restorePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT),
				Map.of("save", Map.of("label", "Trước khi khôi phục")), owner.headers());
		Response discarded = http.postJson(restorePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), noSave(),
				owner.headers());
		Response unsaid = http.post(restorePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), owner.headers());

		assertThat(saved.status()).isEqualTo(200);
		assertThat(saved.text("restoredFrom")).isEqualTo(FakeCollabServer.EXISTING_SNAPSHOT.toString());
		assertThat(saved.text("savedSnapshotId")).isNotBlank();
		assertThat(saved.json().path("diagrams").path(0).path("diagramId").asString()).isEqualTo("d-1");
		assertThat(discarded.status()).isEqualTo(200);
		assertThat(discarded.json().path("savedSnapshotId").isNull()).isTrue();
		assertThat(unsaid.status()).isEqualTo(400);

		assertThat(collab.calls()).hasSize(2).allSatisfy(call -> assertThat(call.path())
				.isEqualTo("/internal/docs/" + projectId + "/snapshots/" + FakeCollabServer.EXISTING_SNAPSHOT
						+ "/restore"));
		assertThat(collab.calls().get(0).body().path("save").path("label").asString()).isEqualTo("Trước khi khôi phục");
		// "Don't save" travels as an explicit null, which the collaboration service requires.
		assertThat(collab.calls().get(1).body().has("save")).isTrue();
		assertThat(collab.calls().get(1).body().path("save").isNull()).isTrue();
	}

	@Test
	void somebodyWhoIsNotAMemberIsNotEvenProxied() {
		TestUser owner = newUser();
		TestUser stranger = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		UUID snapshot = FakeCollabServer.EXISTING_SNAPSHOT;

		assertThat(http.get(snapshotsPath(projectId), stranger.headers()).status()).isEqualTo(404);
		assertThat(http.get(snapshotPath(projectId, snapshot), stranger.headers()).status()).isEqualTo(404);
		assertThat(http.postJson(snapshotsPath(projectId), NAMED, stranger.headers()).status()).isEqualTo(404);
		assertThat(http.postJson(overwritePath(projectId, snapshot), NAMED, stranger.headers()).status())
				.isEqualTo(404);
		assertThat(http.patchJson(snapshotPath(projectId, snapshot), NAMED, stranger.headers()).status())
				.isEqualTo(404);
		assertThat(http.postJson(restorePath(projectId, snapshot), noSave(), stranger.headers()).status())
				.isEqualTo(404);

		assertThat(collab.calls()).isEmpty();
	}

	@Test
	void aSnapshotOfAnotherProjectIsNotFound() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		collab.forgetSnapshot();

		Response refused = http.postJson(restorePath(projectId, UUID.randomUUID()), noSave(), owner.headers());
		Response preview = http.get(snapshotPath(projectId, UUID.randomUUID()), owner.headers());

		assertThat(refused.status()).isEqualTo(404);
		assertThat(refused.problemCode()).isEqualTo("not-found");
		assertThat(preview.status()).isEqualTo(404);
	}

	@Test
	void saysSoWhenTheCollaborationServiceIsDown() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		collab.breakDown();

		Response refused = http.get(snapshotsPath(projectId), owner.headers());

		assertThat(refused.status()).isEqualTo(503);
		assertThat(refused.problemCode()).isEqualTo("service-unavailable");
		// Never an empty list: "there are no snapshots" and "we could not find out" are different answers.
		assertThat(refused.json().isArray()).isFalse();
	}

	/** `{"save": null}`: a map that holds a null, because "don't save" is an answer and has to be sent. */
	private static Map<String, Object> noSave() {
		return Collections.singletonMap("save", null);
	}

	private static String snapshotsPath(UUID projectId) {
		return "/projects/" + projectId + "/snapshots";
	}

	private static String snapshotPath(UUID projectId, UUID snapshotId) {
		return snapshotsPath(projectId) + "/" + snapshotId;
	}

	private static String overwritePath(UUID projectId, UUID snapshotId) {
		return snapshotPath(projectId, snapshotId) + "/overwrite";
	}

	private static String restorePath(UUID projectId, UUID snapshotId) {
		return snapshotPath(projectId, snapshotId) + "/restore";
	}
}
