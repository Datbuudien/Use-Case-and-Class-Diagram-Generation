package com.umlcollab.auth.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.auth.support.ApiTestBase;
import com.umlcollab.auth.support.HttpTestClient.Response;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;

/** Account ids to emails and back, for the other services only. */
class AccountDirectoryApiIT extends ApiTestBase {

	private static final String PASSWORD = "correct horse battery";
	private static final Map<String, String> INTERNAL = Map.of("X-Internal-Token", INTERNAL_TOKEN);

	@Test
	void findsTheAccountOfAnEmailWhateverItsCase() {
		String email = uniqueEmail("Quota.Member");
		String id = register(email).text("id");

		Response found = http.postJson("/internal/users/by-email", Map.of("email", email.toUpperCase()), INTERNAL);

		assertThat(found.status()).isEqualTo(200);
		assertThat(found.text("id")).isEqualTo(id);
		assertThat(found.text("email")).isEqualTo(email.toLowerCase());
		assertThat(found.text("displayName")).isEqualTo("Nguyễn Văn A");
		assertThat(found.body()).doesNotContain("password").doesNotContain("role");
	}

	@Test
	void answersNotFoundForAnUnknownEmail() {
		Response missing = http.postJson("/internal/users/by-email", Map.of("email", uniqueEmail("ghost")), INTERNAL);

		assertThat(missing.status()).isEqualTo(404);
		assertThat(missing.problemCode()).isEqualTo("not-found");
	}

	@Test
	void namesAccountsByIdLeavingOutTheUnknownOnes() {
		String first = register(uniqueEmail("first")).text("id");
		String second = register(uniqueEmail("second")).text("id");

		Response named = http.postJson("/internal/users/lookup",
				Map.of("ids", List.of(first, second, UUID.randomUUID().toString())), INTERNAL);

		assertThat(named.status()).isEqualTo(200);
		assertThat(ids(named.json())).containsExactlyInAnyOrder(first, second);
	}

	@Test
	void listsEveryAccountByEmail() {
		String later = uniqueEmail("zz-listed");
		String earlier = uniqueEmail("aa-listed");
		String laterId = register(later).text("id");
		String earlierId = register(earlier).text("id");

		Response all = http.get("/internal/users", INTERNAL);

		assertThat(all.status()).isEqualTo(200);
		List<String> emails = all.json().valueStream().map(account -> account.path("email").asString()).toList();
		assertThat(ids(all.json())).contains(laterId, earlierId);
		// By email, in the database's own collation: only the order of two plainly different emails is checked.
		assertThat(emails.indexOf(earlier)).isLessThan(emails.indexOf(later));
		assertThat(http.get("/internal/users", Map.of("X-Internal-Token", "wrong")).status()).isEqualTo(401);
	}

	@Test
	void refusesALookupWithoutAListOfIds() {
		assertThat(http.postJson("/internal/users/lookup", Map.of(), INTERNAL).status()).isEqualTo(400);
	}

	@Test
	void keepsTheDirectoryFromAnybodyWithoutTheInternalToken() {
		String email = uniqueEmail("curious");
		register(email);
		String token = http.postJson("/auth/login", Map.of("email", email, "password", PASSWORD)).text("accessToken");
		Map<String, Object> body = Map.of("ids", List.of(UUID.randomUUID().toString()));

		assertThat(http.postJson("/internal/users/lookup", body, Map.of("X-Internal-Token", "wrong")).status())
			.isEqualTo(401);
		// A signed-in user is not a service.
		assertThat(http.postJson("/internal/users/by-email", Map.of("email", email),
				Map.of("Authorization", "Bearer " + token))
			.status()).isIn(401, 403);
	}

	private static List<String> ids(JsonNode accounts) {
		return accounts.valueStream().map(account -> account.path("id").asString()).toList();
	}

	private Response register(String email) {
		return http.postJson("/auth/register",
				Map.of("email", email, "password", PASSWORD, "displayName", "Nguyễn Văn A"));
	}
}
