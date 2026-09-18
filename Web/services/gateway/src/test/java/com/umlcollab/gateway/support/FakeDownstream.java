package com.umlcollab.gateway.support;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Optional;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Stands in for a service behind the gateway. It records what actually arrived — path, method and headers — so a test
 * can assert on the request the service would have seen, rather than on whatever the gateway claims to have sent.
 */
public final class FakeDownstream {

	private static final String BODY = "{\"answered\":true}";

	/**
	 * The real services answer cross-origin requests themselves as well, because they can also be reached directly
	 * inside the Docker network. Sending the header here keeps the duplicate-header problem visible to the tests.
	 */
	private static final String ALLOWED_ORIGIN = "http://localhost:5173";

	private final HttpServer server;
	private final List<Received> received = new CopyOnWriteArrayList<>();

	public FakeDownstream() {
		try {
			this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
		server.createContext("/", this::record);
		server.start();
	}

	public String baseUrl() {
		return "http://127.0.0.1:" + server.getAddress().getPort();
	}

	public void stop() {
		server.stop(0);
	}

	public void reset() {
		received.clear();
	}

	public List<Received> received() {
		return List.copyOf(received);
	}

	public Received lastRequest() {
		if (received.isEmpty()) {
			throw new AssertionError("the gateway did not forward anything to this service");
		}
		return received.get(received.size() - 1);
	}

	private void record(HttpExchange exchange) throws IOException {
		received.add(new Received(exchange.getRequestMethod(), exchange.getRequestURI().getPath(),
				Map.copyOf(exchange.getRequestHeaders())));
		byte[] body = BODY.getBytes(StandardCharsets.UTF_8);
		exchange.getResponseHeaders().add("Content-Type", "application/json");
		exchange.getResponseHeaders().add("Access-Control-Allow-Origin", ALLOWED_ORIGIN);
		exchange.getResponseHeaders().add("Access-Control-Allow-Credentials", "true");
		exchange.sendResponseHeaders(200, body.length);
		exchange.getResponseBody().write(body);
		exchange.close();
	}

	/** One request as the service behind the gateway received it. */
	public record Received(String method, String path, Map<String, List<String>> headers) {

		/** Header names arrive capitalised differently depending on the client, so the lookup ignores case. */
		public Optional<String> header(String name) {
			return headers.entrySet()
					.stream()
					.filter(entry -> entry.getKey().equalsIgnoreCase(name))
					.flatMap(entry -> entry.getValue().stream())
					.findFirst();
		}

		public boolean hasHeader(String name) {
			return header(name).isPresent();
		}

		public List<String> headerNames() {
			return headers.keySet().stream().map(name -> name.toLowerCase(Locale.ROOT)).sorted().toList();
		}
	}
}
