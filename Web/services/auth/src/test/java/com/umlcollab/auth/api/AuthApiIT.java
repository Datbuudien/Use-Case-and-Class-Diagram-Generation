package com.umlcollab.auth.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.auth.support.ApiTestBase;
import com.umlcollab.auth.support.HttpTestClient.Response;
import java.util.Map;
import org.junit.jupiter.api.Test;

/** Register, login, refresh and logout as the browser goes through them. */
class AuthApiIT extends ApiTestBase {

	private static final String PASSWORD = "correct horse battery";

	@Test
	void registersThenLogsInAndReadsItsOwnAccount() {
		String email = uniqueEmail("member");
		Response registered = register(email, PASSWORD);
		assertThat(registered.status()).isEqualTo(201);
		assertThat(registered.text("email")).isEqualTo(email);
		assertThat(registered.json().path("roles").get(0).asString()).isEqualTo("USER");
		assertThat(registered.body()).doesNotContain(PASSWORD);

		Response loggedIn = login(email, PASSWORD);
		assertThat(loggedIn.status()).isEqualTo(200);
		assertThat(loggedIn.json().path("expiresIn").asLong()).isEqualTo(900);
		String cookie = loggedIn.setCookie("refresh_token").orElseThrow();
		assertThat(cookie).contains("HttpOnly").contains("SameSite=Strict").contains("Path=/api/auth");

		Response me = http.get("/auth/me", bearer(loggedIn.text("accessToken")));
		assertThat(me.status()).isEqualTo(200);
		assertThat(me.text("email")).isEqualTo(email);
	}

	@Test
	void normalizesTheEmailAndRefusesADuplicateAccount() {
		String email = uniqueEmail("Mixed.Case");
		assertThat(register(email, PASSWORD).text("email")).isEqualTo(email.toLowerCase());

		Response duplicate = register(email.toUpperCase(), PASSWORD);
		assertThat(duplicate.status()).isEqualTo(409);
		assertThat(duplicate.problemCode()).isEqualTo("email-taken");
	}

	@Test
	void rejectsAWrongPasswordAndAnUnknownEmailTheSameWay() {
		String email = uniqueEmail("member");
		register(email, PASSWORD);

		Response wrongPassword = login(email, "not the password");
		Response unknownEmail = login(uniqueEmail("ghost"), PASSWORD);
		assertThat(wrongPassword.status()).isEqualTo(401);
		assertThat(unknownEmail.status()).isEqualTo(401);
		assertThat(wrongPassword.problemCode()).isEqualTo("invalid-credentials");
		assertThat(unknownEmail.problemCode()).isEqualTo(wrongPassword.problemCode());
	}

	@Test
	void refusesMoreLoginsAfterFiveFailures() {
		String email = uniqueEmail("brute");
		register(email, PASSWORD);
		for (int attempt = 0; attempt < 5; attempt++) {
			assertThat(login(email, "wrong " + attempt).status()).isEqualTo(401);
		}

		Response throttled = login(email, PASSWORD);
		assertThat(throttled.status()).isEqualTo(429);
		assertThat(throttled.problemCode()).isEqualTo("login-throttled");
		assertThat(throttled.json().path("retryAfterSeconds").asLong()).isPositive();
	}

	@Test
	void forgetsTheFailuresAfterASuccessfulLogin() {
		String email = uniqueEmail("clumsy");
		register(email, PASSWORD);
		for (int attempt = 0; attempt < 4; attempt++) {
			login(email, "wrong " + attempt);
		}

		assertThat(login(email, PASSWORD).status()).isEqualTo(200);
		for (int attempt = 0; attempt < 4; attempt++) {
			assertThat(login(email, "wrong again " + attempt).status()).isEqualTo(401);
		}
	}

	@Test
	void rotatesTheRefreshTokenAndKillsTheOldOne() {
		String email = uniqueEmail("member");
		register(email, PASSWORD);
		String firstRefresh = login(email, PASSWORD).cookieValue("refresh_token");

		Response refreshed = refresh(firstRefresh);
		assertThat(refreshed.status()).isEqualTo(200);
		String secondRefresh = refreshed.cookieValue("refresh_token");
		assertThat(secondRefresh).isNotEqualTo(firstRefresh);
		assertThat(http.get("/auth/me", bearer(refreshed.text("accessToken"))).status()).isEqualTo(200);

		Response reused = refresh(firstRefresh);
		assertThat(reused.status()).isEqualTo(401);
		assertThat(reused.problemCode()).isEqualTo("invalid-refresh");
	}

	@Test
	void revokesTheWholeSessionWhenAnOldRefreshTokenComesBack() {
		String email = uniqueEmail("stolen");
		register(email, PASSWORD);
		String firstRefresh = login(email, PASSWORD).cookieValue("refresh_token");
		String secondRefresh = refresh(firstRefresh).cookieValue("refresh_token");

		// The attacker replays the token that was already rotated: the session is burned for everyone.
		assertThat(refresh(firstRefresh).status()).isEqualTo(401);
		assertThat(refresh(secondRefresh).status()).isEqualTo(401);
	}

	@Test
	void logsOutAndClearsTheCookie() {
		String email = uniqueEmail("member");
		register(email, PASSWORD);
		String refreshToken = login(email, PASSWORD).cookieValue("refresh_token");

		Response loggedOut = http.post("/auth/logout", Map.of("Cookie", "refresh_token=" + refreshToken));
		assertThat(loggedOut.status()).isEqualTo(204);
		assertThat(loggedOut.setCookie("refresh_token").orElseThrow()).contains("Max-Age=0");
		assertThat(refresh(refreshToken).status()).isEqualTo(401);
	}

	@Test
	void refusesToRefreshWithoutACookie() {
		Response response = http.post("/auth/refresh", Map.of());
		assertThat(response.status()).isEqualTo(401);
		assertThat(response.problemCode()).isEqualTo("invalid-refresh");
	}

	@Test
	void refusesCookieEndpointsFromAnotherOrigin() {
		String email = uniqueEmail("member");
		register(email, PASSWORD);
		String refreshToken = login(email, PASSWORD).cookieValue("refresh_token");

		Response response = http.post("/auth/refresh",
				Map.of("Cookie", "refresh_token=" + refreshToken, "Origin", "https://evil.example"));

		// The CORS filter already turns a foreign origin away (RequestOrigin is the second lock, see RequestOriginTest).
		assertThat(response.status()).isEqualTo(403);
		assertThat(response.setCookie("refresh_token")).isEmpty();
		// Nothing was rotated, so the token still works from the real origin.
		assertThat(refresh(refreshToken).status()).isEqualTo(200);
	}

	@Test
	void givesTheAdminRoleToTheConfiguredEmail() {
		Response registered = register("admin@uml.local", PASSWORD);
		assertThat(registered.status()).isEqualTo(201);
		assertThat(registered.json().path("roles").get(0).asString()).isEqualTo("ADMIN");
	}

	@Test
	void refusesAnInvalidRegistration() {
		Response response = http.postJson("/auth/register",
				Map.of("email", "not-an-email", "password", "short", "displayName", ""));
		assertThat(response.status()).isEqualTo(400);
		assertThat(response.problemCode()).isEqualTo("validation");
		assertThat(response.json().path("errors").size()).isEqualTo(3);
	}

	@Test
	void refusesToReadAnAccountWithoutAToken() {
		assertThat(http.get("/auth/me").status()).isEqualTo(401);
	}

	private Response register(String email, String password) {
		return http.postJson("/auth/register",
				Map.of("email", email, "password", password, "displayName", "Nguyễn Văn A"));
	}

	private Response login(String email, String password) {
		return http.postJson("/auth/login", Map.of("email", email, "password", password));
	}

	private Response refresh(String refreshToken) {
		return http.post("/auth/refresh",
				Map.of("Cookie", "refresh_token=" + refreshToken, "Origin", "http://localhost:5173"));
	}

	private static Map<String, String> bearer(String accessToken) {
		return Map.of("Authorization", "Bearer " + accessToken);
	}
}
