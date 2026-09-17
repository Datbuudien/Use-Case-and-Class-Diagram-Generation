package com.umlcollab.auth.support;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Plain HTTP against the running service: the tests see exactly what a browser or another service sees, including
 * status codes, Set-Cookie attributes and problem bodies.
 */
public class HttpTestClient {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(10)).build();
	private final String baseUrl;

	public HttpTestClient(int port) {
		this.baseUrl = "http://localhost:" + port;
	}

	public Response postJson(String path, Object body, Map<String, String> headers) {
		return send(request(path, headers)
				.header("Content-Type", "application/json")
				.POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(body))));
	}

	public Response postJson(String path, Object body) {
		return postJson(path, body, Map.of());
	}

	public Response post(String path, Map<String, String> headers) {
		return send(request(path, headers).POST(HttpRequest.BodyPublishers.noBody()));
	}

	public Response get(String path, Map<String, String> headers) {
		return send(request(path, headers).GET());
	}

	public Response get(String path) {
		return get(path, Map.of());
	}

	private HttpRequest.Builder request(String path, Map<String, String> headers) {
		HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(baseUrl + path));
		headers.forEach(builder::header);
		return builder;
	}

	private Response send(HttpRequest.Builder builder) {
		try {
			HttpResponse<String> response = client.send(builder.build(), HttpResponse.BodyHandlers.ofString());
			return new Response(response.statusCode(), response.body(),
					response.headers().allValues("set-cookie"));
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			throw new IllegalStateException(e);
		}
	}

	public record Response(int status, String body, List<String> setCookies) {

		public JsonNode json() {
			return JSON.readTree(body);
		}

		public String text(String field) {
			return json().path(field).asString();
		}

		/** The `Set-Cookie` header of that cookie, with all of its attributes. */
		public Optional<String> setCookie(String name) {
			return setCookies.stream().filter(cookie -> cookie.startsWith(name + "=")).findFirst();
		}

		public String cookieValue(String name) {
			return setCookie(name)
					.map(cookie -> cookie.substring(name.length() + 1, cookie.indexOf(';')))
					.orElseThrow(() -> new AssertionError("no " + name + " cookie in " + setCookies));
		}

		/** The last segment of the ProblemDetail `type`, which is the stable error code of the API. */
		public String problemCode() {
			String type = text("type");
			return type.substring(type.lastIndexOf('/') + 1);
		}
	}
}
