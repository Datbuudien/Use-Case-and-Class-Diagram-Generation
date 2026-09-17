package com.umlcollab.auth.api;

import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.umlcollab.auth.config.AppProperties;
import com.umlcollab.auth.domain.AuthExceptions.OriginNotAllowedException;
import jakarta.servlet.http.HttpServletRequest;
import java.time.Duration;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.mock.web.MockHttpServletRequest;

/** The cookie endpoints check the origin themselves, whatever the CORS configuration allows. */
class RequestOriginTest {

	private final RequestOrigin requestOrigin = new RequestOrigin(properties(List.of("http://localhost:5173")));

	@Test
	void acceptsAnAllowedOriginAndARequestWithoutOne() {
		assertThatCode(() -> requestOrigin.verify(withOrigin("http://localhost:5173"))).doesNotThrowAnyException();
		assertThatCode(() -> requestOrigin.verify(new MockHttpServletRequest())).doesNotThrowAnyException();
	}

	@Test
	void refusesAnyOtherOrigin() {
		assertThatThrownBy(() -> requestOrigin.verify(withOrigin("https://evil.example")))
				.isInstanceOf(OriginNotAllowedException.class);
	}

	private static HttpServletRequest withOrigin(String origin) {
		MockHttpServletRequest request = new MockHttpServletRequest();
		request.addHeader("Origin", origin);
		return request;
	}

	private static AppProperties properties(List<String> allowedOrigins) {
		return new AppProperties(
				new AppProperties.Jwt("uml-auth", "uml-api", "uml-collab", "private.pem", "public.pem",
						Duration.ofMinutes(15), Duration.ofMinutes(5)),
				new AppProperties.Refresh(Duration.ofDays(7), "/api/auth", false),
				new AppProperties.Login(5, Duration.ofMinutes(15)), List.of(), "internal", allowedOrigins);
	}
}
