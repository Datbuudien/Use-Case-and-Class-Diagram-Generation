package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.FakeAuthServer;
import com.umlcollab.project.support.FakeCollabServer.Call;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;

class MemberDisconnectIT extends ApiTestBase {

	@Test
	void removingAMemberClosesOnlyTheirSockets() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, member, "editor");

		assertThat(http.delete(memberPath(projectId, member), owner.headers()).status()).isEqualTo(204);

		assertThat(disconnects()).singleElement().satisfies(call -> {
			assertThat(call.path()).isEqualTo("/internal/docs/" + projectId + "/members/" + member.id() + "/disconnect");
			assertThat(call.internalToken()).isEqualTo(FakeAuthServer.INTERNAL_TOKEN);
		});
	}

	@Test
	void leavingAProjectClosesThemToo() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, member, "editor");

		assertThat(http.delete(memberPath(projectId, member), member.headers()).status()).isEqualTo(204);

		assertThat(disconnects()).hasSize(1);
	}

	@Test
	void loweringARoleClosesThem() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, member, "editor");

		assertThat(http.patchJson(memberPath(projectId, member), Map.of("role", "viewer"), owner.headers()).status())
				.isEqualTo(200);

		assertThat(disconnects()).hasSize(1);
	}

	@Test
	void raisingARoleRefreshesOnlyThatMember() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, member, "viewer");

		assertThat(http.patchJson(memberPath(projectId, member), Map.of("role", "editor"), owner.headers()).status())
				.isEqualTo(200);

		assertThat(disconnects()).singleElement().satisfies(call -> assertThat(call.path())
				.isEqualTo("/internal/docs/" + projectId + "/members/" + member.id() + "/disconnect"));
		assertThat(http.patchJson(memberPath(projectId, member), Map.of("role", "editor"), owner.headers()).status())
				.isEqualTo(200);
		assertThat(disconnects()).hasSize(1);
	}

	@Test
	void theMembershipChangeStandsWhenTheCollaborationServiceIsUnreachable() {
		TestUser owner = newUser();
		TestUser member = newUser();
		UUID projectId = createProject(owner, "Thư viện");
		addMember(owner, projectId, member, "editor");
		collab.breakDown();

		// The change is already committed by the time the sockets are closed, so answering with an error would be
		// a lie: the member really has been removed.
		assertThat(http.delete(memberPath(projectId, member), owner.headers()).status()).isEqualTo(204);

		assertThat(disconnects()).hasSize(1);
		assertThat(http.get("/projects/" + projectId, member.headers()).status()).isEqualTo(404);
	}

	private List<Call> disconnects() {
		return collab.calls().stream().filter(call -> call.path().endsWith("/disconnect")).toList();
	}

	private static String memberPath(UUID projectId, TestUser member) {
		return "/projects/" + projectId + "/members/" + member.id();
	}
}
