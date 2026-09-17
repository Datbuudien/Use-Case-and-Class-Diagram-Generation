package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.FakeAuthServer;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/** The endpoint the AI and collaboration services use to ask what one account may do with one project. */
class InternalAccessApiIT extends ApiTestBase {

	@Test
	void reportsTheRoleOfAMember() {
		TestUser owner = newUser();
		TestUser viewer = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, viewer, "viewer");

		assertThat(access(projectId, viewer.id()).text("role")).isEqualTo("viewer");
		assertThat(access(projectId, owner.id()).text("role")).isEqualTo("owner");
	}

	@Test
	void needsTheInternalToken() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");
		String path = "/internal/projects/" + projectId + "/access?userId=" + owner.id();

		assertThat(http.get(path, Map.of()).status()).isEqualTo(401);
		assertThat(http.get(path, Map.of("X-Internal-Token", "wrong")).status()).isEqualTo(401);
		// The access token of a real user authenticates, but it does not carry the internal role, so the
		// endpoint stays shut (and the gateway answers 404 for /internal/** before a browser ever gets here).
		assertThat(http.get(path, owner.headers()).status()).isEqualTo(403);
	}

	@Test
	void reportsNothingForAStrangerOrADeletedProject() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");

		assertThat(access(projectId, UUID.randomUUID()).status()).isEqualTo(404);

		http.delete("/projects/" + projectId, owner.headers());
		assertThat(access(projectId, owner.id()).status()).isEqualTo(404);
	}

	private Response access(UUID projectId, UUID userId) {
		return http.get("/internal/projects/" + projectId + "/access?userId=" + userId,
				Map.of("X-Internal-Token", FakeAuthServer.INTERNAL_TOKEN));
	}
}
