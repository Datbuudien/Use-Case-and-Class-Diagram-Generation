package com.umlcollab.project.support;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.stream.Collectors;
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

	/** The newest manual snapshot of the list, the only one an overwrite is accepted for. */
	public static final UUID LATEST_MANUAL = UUID.fromString("66666666-7777-8888-9999-aaaaaaaaaaaa");

	private static final JsonMapper JSON = JsonMapper.builder().build();
	private static final FakeCollabServer INSTANCE = new FakeCollabServer();

	private final HttpServer server;
	private final List<Call> calls = new CopyOnWriteArrayList<>();

	private final Map<UUID, Instant> documentTimes = new ConcurrentHashMap<>();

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

	/** Says the diagrams of a project were last edited at `at`; projects without one have no document. */
	public void documentEditedAt(UUID projectId, Instant at) {
		documentTimes.put(projectId, at);
	}

	public void reset() {
		calls.clear();
		documentTimes.clear();
		this.reachable = true;
		this.snapshotExists = true;
	}

	private void handle(HttpExchange exchange) throws IOException {
		String path = exchange.getRequestURI().getPath();
		String method = exchange.getRequestMethod();
		String internalToken = exchange.getRequestHeaders().getFirst("X-Internal-Token");
		String body = new String(exchange.getRequestBody().readAllBytes(), StandardCharsets.UTF_8);
		Call call = new Call(method, path, internalToken, body.isBlank() ? null : JSON.readTree(body));
		// Every project list asks this; it is a read, and not one of the calls the permission tests count.
		boolean times = path.endsWith("/updated-at");
		if (!times) {
			calls.add(call);
		}

		if (!reachable) {
			respond(exchange, 503, "{\"code\":\"unavailable\"}");
			return;
		}
		if (!FakeAuthServer.INTERNAL_TOKEN.equals(internalToken)) {
			respond(exchange, 401, "{\"code\":\"unauthorized\"}");
			return;
		}
		if (times) {
			respond(exchange, 200, JSON.writeValueAsString(Map.of("updatedAt", documentTimes.entrySet()
					.stream()
					.collect(Collectors.toMap(entry -> entry.getKey().toString(), entry -> entry.getValue().toString())))));
			return;
		}
		if (path.endsWith("/disconnect")) {
			respond(exchange, 204, "");
			return;
		}
		if (path.contains("/snapshots/") && path.endsWith("/restore")) {
			restore(exchange, path, call.body());
			return;
		}
		if (path.contains("/snapshots/") && path.endsWith("/rename")) {
			respond(exchange, 200, snapshot(EXISTING_SNAPSHOT, "before_ai"));
			return;
		}
		if (path.contains("/snapshots/") && path.endsWith("/overwrite")) {
			overwrite(exchange, path);
			return;
		}
		if (path.contains("/snapshots/")) {
			UUID snapshotId = UUID.fromString(path.substring(path.lastIndexOf('/') + 1));
			if (!snapshotExists) {
				respond(exchange, 404, "{\"code\":\"not-found\"}");
				return;
			}
			respond(exchange, "GET".equals(method) ? 200 : 404, "GET".equals(method) ? detail(snapshotId) : "{}");
			return;
		}
		if (path.endsWith("/snapshots")) {
			respond(exchange, 200, "GET".equals(method) ? list() : snapshot(LATEST_MANUAL, "manual"));
			return;
		}
		respond(exchange, 404, "{\"code\":\"not-found\"}");
	}

	/** Like the collaboration service: `save` must be present, and a null one keeps nothing of the replaced state. */
	private void restore(HttpExchange exchange, String path, JsonNode body) throws IOException {
		if (!snapshotExists) {
			respond(exchange, 404, "{\"code\":\"not-found\"}");
			return;
		}
		if (body == null || !body.has("save")) {
			respond(exchange, 400, "{\"code\":\"invalid-request\"}");
			return;
		}
		String snapshotId = path.substring(path.indexOf("/snapshots/") + "/snapshots/".length(),
				path.lastIndexOf("/restore"));
		String saved = body.get("save").isNull() ? "null" : "\"" + UUID.randomUUID() + "\"";
		respond(exchange, 200, """
				{"savedSnapshotId":%s,"restoredFrom":"%s",\
				"diagrams":[{"diagramId":"d-1","type":"usecase","name":"Use Case"}]}"""
				.formatted(saved, snapshotId));
	}

	/** Only {@link #LATEST_MANUAL} may be overwritten; the snapshot of the list is a before_ai one. */
	private static void overwrite(HttpExchange exchange, String path) throws IOException {
		if (path.contains(LATEST_MANUAL.toString())) {
			respond(exchange, 200, snapshot(LATEST_MANUAL, "manual"));
			return;
		}
		respond(exchange, 409, """
				{"code":"snapshot-not-overwritable","message":"a before_ai snapshot is never overwritten"}""");
	}

	private static String list() {
		return "{\"snapshots\":[%s,%s]}".formatted(snapshot(LATEST_MANUAL, "manual"),
				snapshot(EXISTING_SNAPSHOT, "before_ai"));
	}

	private static String detail(UUID id) {
		String summary = snapshot(id, "before_ai");
		return summary.substring(0, summary.length() - 1) + """
				,"ir":{"schemaVersion":"1.2","exportedAt":"2026-09-19T08:30:00.000Z",\
				"diagrams":[{"id":"d-2","type":"class","name":"Class","idToKey":{},\
				"ir":{"schemaVersion":"1.2","classes":[],"relations":[],"constraints":[]}}]}}""";
	}

	/** The shape the collaboration service answers with, including the fields that may be null. */
	private static String snapshot(UUID id, String reason) {
		boolean manual = "manual".equals(reason);
		return """
				{"id":"%s","reason":"%s","label":%s,"note":null,"parentId":%s,"head":%s,\
				"createdBy":"%s","createdAt":"2026-09-19T08:30:00.000Z","updatedAt":"2026-09-19T08:30:00.000Z",\
				"jobId":null,"diagrams":[{"id":"d-1","type":"usecase","name":"Use Case"},\
				{"id":"d-2","type":"class","name":"Class"}]}"""
				.formatted(id, reason, manual ? "\"Bản A\"" : "null",
						manual ? "\"" + EXISTING_SNAPSHOT + "\"" : "null", manual,
						UUID.nameUUIDFromBytes(reason.getBytes(StandardCharsets.UTF_8)));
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
