package com.umlcollab.project.support;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.CopyOnWriteArrayList;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.json.JsonMapper;

/**
 * Stands in for the collaboration service. It answers the internal API the project service proxies to, and records
 * every call, so a test can tell "the request was refused here" from "it was passed on and refused there" — the
 * distinction the authorization tests are about.
 */
public final class FakeCollabServer {

	/** A snapshot this server always has, so a list has something in it without a document being written first. */
	public static final UUID EXISTING_SNAPSHOT = UUID.fromString("11111111-2222-3333-4444-555555555555");

	private static final JsonMapper JSON = JsonMapper.builder().build();
	private static final FakeCollabServer INSTANCE = new FakeCollabServer();

	private final HttpServer server;
	private final List<Call> calls = new CopyOnWriteArrayList<>();

	private volatile boolean reachable = true;
	private volatile boolean snapshotExists = true;

	private FakeCollabServer() {
		try {
			this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
		server.createContext("/internal/docs/", this::handle);
		server.start();
		Runtime.getRuntime().addShutdownHook(new Thread(() -> server.stop(0)));
	}

	public static FakeCollabServer instance() {
		return INSTANCE;
	}

	public String baseUrl() {
		return "http://127.0.0.1:" + server.getAddress().getPort();
	}

	public List<Call> calls() {
		return Collections.unmodifiableList(calls);
	}

	/** The calls that were not just reading: what must not happen when a viewer or a stranger asks. */
	public List<Call> writes() {
		return calls.stream().filter(call -> !"GET".equals(call.method())).toList();
	}

	/** Makes every call fail, the way a service that is down or unreachable would. */
	public void breakDown() {
		this.reachable = false;
	}

	/** Makes a restore answer 404, the way an unknown snapshot or one of another project does. */
	public void forgetSnapshot() {
		this.snapshotExists = false;
	}

	public void reset() {
		calls.clear();
		this.reachable = true;
		this.snapshotExists = true;
	}

	private void handle(HttpExchange exchange) throws IOException {
		String path = exchange.getRequestURI().getPath();
		String method = exchange.getRequestMethod();
		String internalToken = exchange.getRequestHeaders().getFirst("X-Internal-Token");
		String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
		calls.add(new Call(method, path, internalToken, body.isBlank() ? null : JSON.readTree(body)));

		if (!reachable) {
			respond(exchange, 503, "{\"code\":\"unavailable\"}");
			return;
		}
		if (!FakeAuthServer.INTERNAL_TOKEN.equals(internalToken)) {
			respond(exchange, 401, "{\"code\":\"unauthorized\"}");
			return;
		}
		if (path.endsWith("/disconnect")) {
			respond(exchange, 204, "");
			return;
		}
		if (path.contains("/snapshots/") && path.endsWith("/restore")) {
			restore(exchange, path);
			return;
		}
		if (path.endsWith("/snapshots")) {
			respond(exchange, 200, "GET".equals(method) ? list() : snapshot(EXISTING_SNAPSHOT, "manual"));
			return;
		}
		respond(exchange, 404, "{\"code\":\"not-found\"}");
	}

	private void restore(HttpExchange exchange, String path) throws IOException {
		if (!snapshotExists) {
			respond(exchange, 404, "{\"code\":\"not-found\"}");
			return;
		}
		String snapshotId = path.substring(path.indexOf("/snapshots/") + "/snapshots/".length(),
				path.lastIndexOf("/restore"));
		respond(exchange, 200, """
				{"snapshotId":"%s","restoredFrom":"%s",\
				"diagrams":[{"diagramId":"d-1","type":"usecase","name":"Use Case"}]}"""
				.formatted(UUID.randomUUID(), snapshotId));
	}

	private static String list() {
		return "{\"snapshots\":[%s]}".formatted(snapshot(EXISTING_SNAPSHOT, "before_ai"));
	}

	/** The shape the collaboration service answers with, including the fields that may be null. */
	private static String snapshot(UUID id, String reason) {
		return """
				{"id":"%s","reason":"%s","createdBy":"%s","createdAt":"2026-09-19T08:30:00.000Z","jobId":null,\
				"diagrams":[{"id":"d-1","type":"usecase","name":"Use Case"},\
				{"id":"d-2","type":"class","name":"Class"}]}"""
				.formatted(id, reason, UUID.nameUUIDFromBytes(reason.getBytes(StandardCharsets.UTF_8)));
	}

	private static void respond(HttpExchange exchange, int status, String body) throws IOException {
		byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
		if (bytes.length == 0) {
			exchange.sendResponseHeaders(status, -1);
			exchange.close();
			return;
		}
		exchange.getResponseHeaders().add("Content-Type", "application/json");
		exchange.sendResponseHeaders(status, bytes.length);
		exchange.getResponseBody().write(bytes);
		exchange.close();
	}

	/** What the project service asked for: enough to check the path, the shared token and who it said was asking. */
	public record Call(String method, String path, String internalToken, JsonNode body) {

		public String userId() {
			return body == null ? null : body.path("userId").asString();
		}
	}
}
