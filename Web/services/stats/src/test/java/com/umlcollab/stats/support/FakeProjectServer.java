package com.umlcollab.stats.support;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The project service's internal access check, as the real one answers it: 200 {@code {"role": …}} for a member, 404
 * for anybody else, 401 without the internal token.
 */
public final class FakeProjectServer {

	public static final String INTERNAL_TOKEN = "internal-token-for-tests";

	private static final Pattern ACCESS = Pattern.compile("/internal/projects/([^/]+)/access");
	private static final Pattern USER = Pattern.compile("(?:^|&)userId=([^&]+)");
	private static final FakeProjectServer INSTANCE = new FakeProjectServer();

	private final HttpServer server;
	private final Map<String, String> roles = new ConcurrentHashMap<>();
	private final List<AccessCall> calls = new CopyOnWriteArrayList<>();

	private volatile boolean reachable = true;

	private FakeProjectServer() {
		try {
			this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
		server.createContext("/internal/projects/", this::access);
		server.start();
		Runtime.getRuntime().addShutdownHook(new Thread(() -> server.stop(0)));
	}

	public static FakeProjectServer instance() {
		return INSTANCE;
	}

	public String baseUrl() {
		return "http://127.0.0.1:" + server.getAddress().getPort();
	}

	public void addMember(UUID projectId, UUID userId, String role) {
		roles.put(projectId + "/" + userId, role);
	}

	/** Answers 503 from now on, the way a project service that is down behind a proxy would. */
	public void breakDown() {
		this.reachable = false;
	}

	public List<AccessCall> calls() {
		return Collections.unmodifiableList(calls);
	}

	public void reset() {
		calls.clear();
		this.reachable = true;
	}

	private void access(HttpExchange exchange) throws IOException {
		Matcher path = ACCESS.matcher(exchange.getRequestURI().getPath());
		Matcher user = USER.matcher(String.valueOf(exchange.getRequestURI().getQuery()));
		if (!path.matches() || !user.find()) {
			respond(exchange, 400, "{}");
			return;
		}
		String internalToken = exchange.getRequestHeaders().getFirst("X-Internal-Token");
		calls.add(new AccessCall(path.group(1), user.group(1), internalToken));
		if (!reachable) {
			respond(exchange, 503, "{\"detail\":\"down\"}");
			return;
		}
		if (!INTERNAL_TOKEN.equals(internalToken)) {
			respond(exchange, 401, "{\"detail\":\"unauthorized\"}");
			return;
		}
		String role = roles.get(path.group(1) + "/" + user.group(1));
		if (role == null) {
			respond(exchange, 404, "{\"detail\":\"No such project\"}");
			return;
		}
		respond(exchange, 200, "{\"role\":\"%s\"}".formatted(role));
	}

	private static void respond(HttpExchange exchange, int status, String body) throws IOException {
		byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
		exchange.getResponseHeaders().add("Content-Type", "application/json");
		exchange.sendResponseHeaders(status, bytes.length);
		exchange.getResponseBody().write(bytes);
		exchange.close();
	}

	public record AccessCall(String projectId, String userId, String internalToken) {
	}
}
