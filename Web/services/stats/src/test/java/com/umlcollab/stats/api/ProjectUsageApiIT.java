package com.umlcollab.stats.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.stats.support.ApiTestBase;
import com.umlcollab.stats.support.FakeProjectServer;
import com.umlcollab.stats.support.FakeProjectServer.AccessCall;
import com.umlcollab.stats.support.HttpTestClient.Response;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;

/** A project's usage is for its members, whoever of them made the calls. */
class ProjectUsageApiIT extends ApiTestBase {

	private static final String RANGE = "?granularity=day&from=2031-08-01&to=2031-08-03";

	private UUID project;
	private UUID owner;
	private UUID viewer;

	@BeforeEach
	void seed() {
		project = UUID.randomUUID();
		owner = UUID.randomUUID();
		viewer = UUID.randomUUID();
		projects.addMember(project, owner, "owner");
		projects.addMember(project, viewer, "viewer");
		record(call(owner, "2031-08-01T03:00:00Z").project(project).tokens(100, 10));
		record(call(owner, "2031-08-02T03:00:00Z").project(project).tokens(200, 20));
		record(call(viewer, "2031-08-02T04:00:00Z").project(project).tokens(1000, 100));
		record(call(viewer, "2031-08-02T04:01:00Z").project(project).tokens(1000, 100).cacheHit());
		// The same people on another project.
		record(call(owner, "2031-08-02T03:00:00Z").tokens(5555, 555));
	}

	@Test
	void showsAMemberEveryCallOnTheProject() {
		Response response = http.get(usage(project), as(viewer));

		assertThat(response.status()).as(response.body()).isEqualTo(200);
		JsonNode body = response.json();
		assertThat(body.path("projectId").asString()).isEqualTo(project.toString());
		assertThat(body.path("points")).hasSize(3);
		assertThat(body.path("points").get(1).path("requests").asLong()).isEqualTo(3);
		assertThat(body.path("points").get(1).path("tokensIn").asLong()).isEqualTo(1200);
		assertThat(body.path("points").get(2).path("requests").asLong()).isZero();
		assertThat(body.path("totals").path("tokensIn").asLong()).isEqualTo(1300);
		JsonNode byUser = body.path("byUser");
		assertThat(byUser).hasSize(2);
		assertThat(byUser.get(0).path("userId").asString()).isEqualTo(viewer.toString());
		assertThat(byUser.get(0).path("requests").asLong()).isEqualTo(2);
		assertThat(byUser.get(0).path("tokensIn").asLong()).isEqualTo(1000);
		assertThat(byUser.get(1).path("userId").asString()).isEqualTo(owner.toString());
	}

	@Test
	void asksTheProjectServiceWithTheInternalToken() {
		http.get(usage(project), as(owner));

		assertThat(projects.calls()).containsExactly(
				new AccessCall(project.toString(), owner.toString(), FakeProjectServer.INTERNAL_TOKEN));
	}

	@Test
	void tellsANonMemberThereIsNoSuchProject() {
		Response response = http.get(usage(project), as(UUID.randomUUID()));

		assertThat(response.status()).isEqualTo(404);
		assertThat(response.problemCode()).isEqualTo("not-found");
		assertThat(response.body()).doesNotContain("tokensIn");
	}

	@Test
	void anAdministratorIsNoMemberEither() {
		Response response = http.get(usage(project), asAdmin());

		assertThat(response.status()).isEqualTo(404);
	}

	@Test
	void saysSoWhenMembershipCannotBeChecked() {
		projects.breakDown();

		Response response = http.get(usage(project), as(owner));

		assertThat(response.status()).isEqualTo(503);
		assertThat(response.problemCode()).isEqualTo("service-unavailable");
	}

	@Test
	void refusesAnIdThatIsNotAUuid() {
		Response response = http.get("/stats/projects/not-a-uuid/usage", as(owner));

		assertThat(response.status()).isEqualTo(400);
		assertThat(projects.calls()).isEmpty();
	}

	private static String usage(UUID project) {
		return "/stats/projects/" + project + "/usage" + RANGE;
	}
}
