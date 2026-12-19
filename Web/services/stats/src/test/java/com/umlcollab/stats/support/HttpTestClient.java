package com.umlcollab.stats.support;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Duration;
import java.util.Map;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/** Plain HTTP against the running service: the tests see exactly what the web app sees. */
public class HttpTestClient {

	private static final JsonMapper JSON = JsonMapper.builder().build();

	private final HttpClient client = HttpClient.newBuilder().connectTimeout(Duration.ofSeconds(10)).build();
	private final String baseUrl;

	public HttpTestClient(int port) {
		this.baseUrl = "http://localhost:" + port;
	}

	public Response get(String path, Map<String, String> headers) {
		return send(request(path, headers).GET());
	}

	public Response putJson(String path, Object body, Map<String, String> headers) {
		return putRaw(path, JSON.writeValueAsString(body), headers);
	}

	public Response putRaw(String path, String body, Map<String, String> headers) {
		return send(request(path, headers).header("Content-Type", "application/json")
			.PUT(HttpRequest.BodyPublishers.ofString(body)));
	}

	public Response postJson(String path, Object body, Map<String, String> headers) {
		return send(request(path, headers).header("Content-Type", "application/json")
			.POST(HttpRequest.BodyPublishers.ofString(JSON.writeValueAsString(body))));
	}

	public Response delete(String path, Map<String, String> headers) {
		return send(request(path, headers).DELETE());
	}

	private HttpRequest.Builder request(String path, Map<String, String> headers) {
		HttpRequest.Builder builder = HttpRequest.newBuilder(URI.create(baseUrl + path));
		headers.forEach(builder::header);
		return builder;
	}

	private Response send(HttpRequest.Builder builder) {
		try {
			HttpResponse<String> response = client.send(builder.build(), HttpResponse.BodyHandlers.ofString());
			return new Response(response.statusCode(), response.body());
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
		catch (InterruptedException e) {
			Thread.currentThread().interrupt();
			throw new IllegalStateException(e);
		}
	}

	public record Response(int status, String body) {

		public JsonNode json() {
			return JSON.readTree(body);
		}

		/** The last segment of the ProblemDetail `type`, which is the stable error code of the API. */
		public String problemCode() {
			String type = json().path("type").asString();
			return type.substring(type.lastIndexOf('/') + 1);
		}
	}
}
