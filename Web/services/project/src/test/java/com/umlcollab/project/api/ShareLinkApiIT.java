package com.umlcollab.project.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.project.domain.ProjectRole;
import com.umlcollab.project.domain.ShareLink;
import com.umlcollab.project.domain.ShareLinkRepository;
import com.umlcollab.project.infra.security.ShareTokens;
import com.umlcollab.project.support.ApiTestBase;
import com.umlcollab.project.support.HttpTestClient.Response;
import java.time.Duration;
import java.time.Instant;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;

/** Invitation links: handing out a role, taking it back, and never taking one away by accident. */
class ShareLinkApiIT extends ApiTestBase {

	@Autowired
	private ShareLinkRepository shareLinks;

	@Test
	void showsTheTokenOnceAndKeepsOnlyItsHash() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");

		Response created = http.postJson(linksPath(projectId), Map.of("role", "viewer", "expiresInDays", 3),
				owner.headers());

		assertThat(created.status()).isEqualTo(201);
		String token = created.text("token");
		assertThat(token).isNotBlank();
		assertThat(created.text("role")).isEqualTo("viewer");
		assertThat(Instant.parse(created.text("expiresAt"))).isAfter(Instant.now().plus(Duration.ofDays(2)));

		Response listed = http.get(linksPath(projectId), owner.headers());
		assertThat(listed.status()).isEqualTo(200);
		assertThat(listed.body()).doesNotContain(token);
		assertThat(listed.json().get(0).path("active").asBoolean()).isTrue();
		// The database holds the digest, not the invitation itself.
		assertThat(shareLinks.findByTokenHash(ShareTokens.hash(token))).isPresent();
		assertThat(shareLinks.findByTokenHash(token)).isEmpty();
	}

	@Test
	void turnsWhoeverRedeemsItIntoAMember() {
		TestUser owner = newUser();
		TestUser guest = newUser();
		UUID projectId = createProject(owner, "Draft");
		String token = shareToken(owner, projectId, "editor");

		Response redeemed = http.post("/share/" + token + "/redeem", guest.headers());

		assertThat(redeemed.status()).isEqualTo(200);
		assertThat(redeemed.text("projectId")).isEqualTo(projectId.toString());
		assertThat(redeemed.text("projectName")).isEqualTo("Draft");
		assertThat(redeemed.text("role")).isEqualTo("editor");
		assertThat(http.get("/projects/" + projectId, guest.headers()).text("role")).isEqualTo("editor");
		// A project with a live link is labelled as shared.
		assertThat(http.get("/projects/" + projectId, owner.headers()).text("visibility")).isEqualTo("link");
	}

	@Test
	void neverLowersTheRoleSomebodyAlreadyHas() {
		TestUser owner = newUser();
		TestUser editor = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, editor, "editor");
		String viewerToken = shareToken(owner, projectId, "viewer");

		assertThat(http.post("/share/" + viewerToken + "/redeem", editor.headers()).text("role")).isEqualTo("editor");
		assertThat(http.post("/share/" + viewerToken + "/redeem", owner.headers()).text("role")).isEqualTo("owner");

		assertThat(http.get("/projects/" + projectId, editor.headers()).text("role")).isEqualTo("editor");
	}

	@Test
	void raisesTheRoleOfAMemberWhenTheLinkOffersMore() {
		TestUser owner = newUser();
		TestUser viewer = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, viewer, "viewer");

		String editorToken = shareToken(owner, projectId, "editor");

		assertThat(http.post("/share/" + editorToken + "/redeem", viewer.headers()).text("role")).isEqualTo("editor");
	}

	@Test
	void stopsWorkingOnceRevoked() {
		TestUser owner = newUser();
		TestUser guest = newUser();
		UUID projectId = createProject(owner, "Draft");
		Response created = http.postJson(linksPath(projectId), Map.of("role", "viewer"), owner.headers());
		String token = created.text("token");

		assertThat(http.delete(linksPath(projectId) + "/" + created.text("id"), owner.headers()).status())
				.isEqualTo(204);

		Response redeemed = http.post("/share/" + token + "/redeem", guest.headers());
		assertThat(redeemed.status()).isEqualTo(404);
		assertThat(redeemed.problemCode()).isEqualTo("not-found");
		// With no live link left the project is private again.
		assertThat(http.get("/projects/" + projectId, owner.headers()).text("visibility")).isEqualTo("private");
	}

	@Test
	void stopsWorkingOnceExpired() {
		TestUser owner = newUser();
		TestUser guest = newUser();
		UUID projectId = createProject(owner, "Draft");
		String token = ShareTokens.newToken();
		Instant past = Instant.now().minus(Duration.ofDays(1));
		shareLinks.save(new ShareLink(projectId, ShareTokens.hash(token), ProjectRole.VIEWER, past, owner.id(), past));

		Response redeemed = http.post("/share/" + token + "/redeem", guest.headers());

		assertThat(redeemed.status()).isEqualTo(404);
		assertThat(http.get("/projects/" + projectId, guest.headers()).status()).isEqualTo(404);
	}

	@Test
	void answersTheSameWayForALinkThatNeverExisted() {
		TestUser guest = newUser();

		Response redeemed = http.post("/share/" + ShareTokens.newToken() + "/redeem", guest.headers());

		assertThat(redeemed.status()).isEqualTo(404);
		assertThat(redeemed.problemCode()).isEqualTo("not-found");
	}

	@Test
	void refusesToGiveAwayOwnershipOrAnAbsurdLifetime() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");

		Response ownership = http.postJson(linksPath(projectId), Map.of("role", "owner"), owner.headers());
		Response tooLong = http.postJson(linksPath(projectId), Map.of("role", "viewer", "expiresInDays", 90),
				owner.headers());
		Response tooShort = http.postJson(linksPath(projectId), Map.of("role", "viewer", "expiresInDays", 0),
				owner.headers());

		assertThat(ownership.status()).isEqualTo(400);
		assertThat(ownership.problemCode()).isEqualTo("validation");
		assertThat(tooLong.status()).isEqualTo(400);
		assertThat(tooLong.problemCode()).isEqualTo("invalid-request");
		assertThat(tooShort.status()).isEqualTo(400);
	}

	@Test
	void keepsShareLinksToTheOwner() {
		TestUser owner = newUser();
		TestUser editor = newUser();
		UUID projectId = createProject(owner, "Draft");
		addMember(owner, projectId, editor, "editor");

		assertThat(http.get(linksPath(projectId), editor.headers()).status()).isEqualTo(403);
		assertThat(http.postJson(linksPath(projectId), Map.of("role", "viewer"), editor.headers()).status())
				.isEqualTo(403);
	}

	@Test
	void reportsALinkOfAnotherProjectAsMissing() {
		TestUser owner = newUser();
		UUID projectId = createProject(owner, "Draft");
		UUID otherProjectId = createProject(owner, "Other");
		Response created = http.postJson(linksPath(otherProjectId), Map.of("role", "viewer"), owner.headers());

		Response revoked = http.delete(linksPath(projectId) + "/" + created.text("id"), owner.headers());

		assertThat(revoked.status()).isEqualTo(404);
	}

	private String shareToken(TestUser owner, UUID projectId, String role) {
		Response created = http.postJson(linksPath(projectId), Map.of("role", role), owner.headers());
		assertThat(created.status()).isEqualTo(201);
		return created.text("token");
	}

	private static String linksPath(UUID projectId) {
		return "/projects/" + projectId + "/share-links";
	}
}
