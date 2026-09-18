package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.FakeAuthServer;
import com.umlcollab.project.support.FakeCollabServer;
import com.umlcollab.project.support.FakeCollabServer.Call;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/**
 * Snapshots are kept by the collaboration service; this service decides who may ask for them. What these tests are
 * really about is the order of the two: a caller who may not do something must be refused <em>here</em>, before the
 * question is passed on at all.
 */
class SnapshotApiIT extends ApiTestBase {

	@Test
	void aViewerSeesTheListButMayNotWriteOrRestoreOne() {
		TestUser owner = newUser();
		TestUser viewer = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, viewer, "viewer");

		Response listed = http.get(snapshotsPath(projectId), viewer.headers());
		assertThat(listed.status()).isEqualTo(200);
		assertThat(listed.json().size()).isEqualTo(1);
		assertThat(listed.json().path(0).path("id").asString()).isEqualTo(FakeCollabServer.EXISTING_SNAPSHOT.toString());
		assertThat(listed.json().path(0).path("reason").asString()).isEqualTo("before_ai");
		assertThat(listed.json().path(0).path("diagrams").size()).isEqualTo(2);

		assertThat(http.post(snapshotsPath(projectId), viewer.headers()).status()).isEqualTo(403);
		assertThat(http.post(restorePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), viewer.headers()).status())
				.isEqualTo(403);

		// Reading was proxied; the two refusals never left this service.
		assertThat(collab.writes()).isEmpty();
	}

	@Test
	void anEditorTakesASnapshotAndTheCallCarriesTheSharedTokenAndWhoAsked() {
		TestUser owner = newUser();
		TestUser editor = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, editor, "editor");

		Response created = http.post(snapshotsPath(projectId), editor.headers());

		assertThat(created.status()).isEqualTo(201);
		assertThat(created.text("id")).isEqualTo(FakeCollabServer.EXISTING_SNAPSHOT.toString());
		assertThat(created.text("reason")).isEqualTo("manual");
		assertThat(collab.calls()).singleElement().satisfies(call -> {
			assertThat(call.method()).isEqualTo("POST");
			assertThat(call.path()).isEqualTo("/internal/docs/" + projectId + "/snapshots");
			assertThat(call.internalToken()).isEqualTo(FakeAuthServer.INTERNAL_TOKEN);
			// The collaboration service records who took the snapshot; it may not take the caller on trust.
			assertThat(call.userId()).isEqualTo(editor.id().toString());
		});
	}

	@Test
	void restoringPassesTheSnapshotOnAndReportsWhatWasReplaced() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");

		Response restored = http.post(restorePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), owner.headers());

		assertThat(restored.status()).isEqualTo(200);
		assertThat(restored.text("restoredFrom")).isEqualTo(FakeCollabServer.EXISTING_SNAPSHOT.toString());
		assertThat(restored.text("snapshotId")).isNotBlank().isNotEqualTo(restored.text("restoredFrom"));
		assertThat(restored.json().path("diagrams").path(0).path("diagramId").asString()).isEqualTo("d-1");
		assertThat(collab.calls()).singleElement()
				.extracting(Call::path)
				.isEqualTo("/internal/docs/" + projectId + "/snapshots/" + FakeCollabServer.EXISTING_SNAPSHOT
						+ "/restore");
	}

	@Test
	void somebodyWhoIsNotAMemberIsNotEvenProxied() {
		TestUser owner = newUser();
		TestUser stranger = newUser();
		UUID projectId = createProject(owner, "Thư viện");

		assertThat(http.get(snapshotsPath(projectId), stranger.headers()).status()).isEqualTo(404);
		assertThat(http.post(snapshotsPath(projectId), stranger.headers()).status()).isEqualTo(404);
		assertThat(http.post(restorePath(projectId, FakeCollabServer.EXISTING_SNAPSHOT), stranger.headers()).status())
				.isEqualTo(404);

		assertThat(collab.calls()).isEmpty();
	}

	@Test
	void aSnapshotOfAnotherProjectIsNotFound() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		collab.forgetSnapshot();

		Response refused = http.post(restorePath(projectId, UUID.randomUUID()), owner.headers());

		assertThat(refused.status()).isEqualTo(404);
		assertThat(refused.problemCode()).isEqualTo("not-found");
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

	private static String snapshotsPath(UUID projectId) {
		return "/projects/" + projectId + "/snapshots";
	}

	private static String restorePath(UUID projectId, UUID snapshotId) {
		return snapshotsPath(projectId) + "/" + snapshotId + "/restore";
	}
}
