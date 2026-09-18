package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.gateway.support.GatewayTestBase;
import com.umlcollab.gateway.support.HttpTestClient.Response;
import java.util.Map;
import org.junit.jupiter.api.Test;

/**
 * The services behind the gateway answer cross-origin requests themselves as well, because they can be reached
 * directly inside the Docker network. Through the gateway that would send the browser two copies of the same header,
 * which browsers reject outright — so the gateway keeps its own and drops the rest.
 */
class CorsApiIT extends GatewayTestBase {

	private static final String WEB_APP = "http://localhost:5173";

	@Test
	void answersThePreflightOfTheWebApp() {
		Response response = http.options("/api/projects",
				Map.of("Origin", WEB_APP, "Access-Control-Request-Method", "GET"));

		assertThat(response.status()).isIn(200, 204);
		assertThat(response.allHeaders("Access-Control-Allow-Origin")).containsExactly(WEB_APP);
	}

	@Test
	void sendsExactlyOneAllowOriginHeaderOnARealCall() {
		Response response = http.get("/api/projects", withOrigin());

		assertThat(response.status()).isEqualTo(200);
		assertThat(response.allHeaders("Access-Control-Allow-Origin")).containsExactly(WEB_APP);
		assertThat(response.allHeaders("Access-Control-Allow-Credentials")).containsExactly("true");
	}

	@Test
	void refusesAPreflightFromAnOriginThatIsNotOurs() {
		Response response = http.options("/api/projects",
				Map.of("Origin", "https://evil.example", "Access-Control-Request-Method", "GET"));

		assertThat(response.allHeaders("Access-Control-Allow-Origin")).isEmpty();
	}

	private Map<String, String> withOrigin() {
		return Map.of("Authorization", signedIn().get("Authorization"), "Origin", WEB_APP);
	}
}
