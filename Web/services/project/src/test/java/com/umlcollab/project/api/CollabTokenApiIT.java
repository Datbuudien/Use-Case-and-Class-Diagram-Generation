package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.FakeAuthServer;
import com.umlcollab.project.support.FakeAuthServer.CollabTokenCall;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.util.UUID;
import org.junit.jupiter.api.Test;

/** Collaboration tokens are minted by auth after this service has checked the role (the token model of KI-007). */
class CollabTokenApiIT extends ApiTestBase {

	@Test
	void asksAuthForATokenThatCarriesTheRoleOfTheCaller() {
		TestUser owner = newUser();
		TestUser viewer = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, viewer, "viewer");

		Response issued = http.post(tokenPath(projectId), viewer.headers());

		assertThat(issued.status()).isEqualTo(200);
		assertThat(issued.text("token")).isNotBlank();
		assertThat(issued.text("role")).isEqualTo("viewer");
		assertThat(issued.json().path("expiresIn").asLong()).isEqualTo(FakeAuthServer.COLLAB_TOKEN_TTL.toSeconds());

		assertThat(auth.collabCalls()).singleElement()
				.isEqualTo(new CollabTokenCall(FakeAuthServer.INTERNAL_TOKEN, viewer.id().toString(),
						projectId.toString(), "viewer"));
	}

	@Test
	void mintsAnOwnerTokenForAnOwner() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");

		assertThat(http.post(tokenPath(projectId), owner.headers()).text("role")).isEqualTo("owner");
		assertThat(auth.collabCalls()).singleElement().extracting(CollabTokenCall::role).isEqualTo("owner");
	}

	@Test
	void doesNotEvenAskForSomebodyWhoIsNotAMember() {
		TestUser owner = newUser();
		TestUser stranger = newUser();
		UUID projectId = createProject(owner, "Draft");

		Response refused = http.post(tokenPath(projectId), stranger.headers());

		assertThat(refused.status()).isEqualTo(404);
		assertThat(auth.collabCalls()).isEmpty();
	}

	@Test
	void saysSoWhenAuthCannotSign() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");
		auth.breakDown();

		Response refused = http.post(tokenPath(projectId), owner.headers());

		assertThat(refused.status()).isEqualTo(503);
		assertThat(refused.problemCode()).isEqualTo("service-unavailable");
		// No half-usable answer: the body carries no token field at all.
		assertThat(refused.json().has("token")).isFalse();
	}

	private static String tokenPath(UUID projectId) {
		return "/projects/" + projectId + "/collab-token";
	}
}
