package com.umlcollab.gateway.support;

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
 * Plain HTTP against the running gateway: the tests see exactly what a browser sees, including status codes, problem
 * bodies and the headers the gateway adds.
 */
public class HttpTestClient {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private final HttpClient client = HttpClient.newBuilder()
			.connectTimeout(Duration.ofSeconds(10))
			.followRedirects(HttpClient.Redirect.NEVER)
			.build();

	private final String baseUrl;

	public HttpTestClient(int port) {
		this.baseUrl = "http://localhost:" + port;
	}

	public Response get(String path, Map<String, String> headers) {
		return send(request(path, headers).GET());
	}

	public Response post(String path, Map<String, String> headers) {
		return send(request(path, headers).POST(HttpRequest.BodyPublishers.noBody()));
	}

	public Response putJson(String path, String json, Map<String, String> headers) {
		return send(request(path, headers).header("Content-Type", "application/json")
				.PUT(HttpRequest.BodyPublishers.ofString(json)));
	}

	public Response delete(String path, Map<String, String> headers) {
		return send(request(path, headers).DELETE());
	}

	public Response options(String path, Map<String, String> headers) {
		return send(request(path, headers).method("OPTIONS", HttpRequest.BodyPublishers.noBody()));
	}

	private HttpRequest.Builder request(String path, Map<String, String> headers) {
		HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(baseUrl + path));
		headers.forEach(builder::header);
		return builder;
	}

	private Response send(HttpRequest.Builder builder) {
		try {
			HttpResponse<String> response = client.send(builder.build(), HttpResponse.BodyHandlers.ofString());
			return new Response(response.statusCode(), response.body(), response.headers().map());
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			throw new IllegalStateException(e);
		}
	}

	public record Response(int status, String body, Map<String, List<String>> headers) {

		public JsonNode json() {
			return JSON.readTree(body);
		}

		/** The last segment of the ProblemDetail `type`, which is the stable error code of the API. */
		public String problemCode() {
			String type = json().path("type").asString();
			return type.substring(type.lastIndexOf('/') + 1);
		}

		public Optional<String> header(String name) {
			return headers.entrySet()
					.stream()
					.filter(entry -> entry.getKey().equalsIgnoreCase(name))
					.flatMap(entry -> entry.getValue().stream())
					.findFirst();
		}

		public List<String> allHeaders(String name) {
			return headers.entrySet()
					.stream()
					.filter(entry -> entry.getKey().equalsIgnoreCase(name))
					.flatMap(entry -> entry.getValue().stream())
					.toList();
		}
	}
}
