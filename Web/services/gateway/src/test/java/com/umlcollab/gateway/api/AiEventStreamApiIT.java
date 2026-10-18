package com.umlcollab.gateway.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.sun.net.httpserver.HttpExchange;
import com.sun.net.httpserver.HttpServer;
import com.umlcollab.gateway.TestcontainersConfiguration;
import com.umlcollab.gateway.support.FakeAuthServer;
import com.umlcollab.gateway.support.TestDownstreams;
import java.io.IOException;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.net.InetSocketAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.atomic.AtomicReference;
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterAll;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;

/**
 * Job progress travels as server-sent events through the gateway. Every event must reach the browser as soon as the
 * AI service writes it (nothing buffered until the stream ends), and the AI route must not be cut off by a response
 * timeout — set deliberately short (1 s) here for every route.
 *
 * <p>The gateway's response timeout only covers the wait for the response headers, not the gaps between events: a
 * pause mid-stream is never cut. What the route's {@code response-timeout: -1} buys is a service that is slow to
 * answer at all (a job queued behind another one); without it the second test gets 504.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Import(TestcontainersConfiguration.class)
class AiEventStreamApiIT {

	private static final Duration PAUSE = Duration.ofMillis(2500);

	private static final SlowEventStream AI = new SlowEventStream(PAUSE);

	@LocalServerPort
	private int port;

	@DynamicPropertySource
	static void gateway(DynamicPropertyRegistry registry) {
		TestDownstreams.registerUrls(registry, AI::baseUrl);
		TestDownstreams.registerGenerousRateLimits(registry);
		registry.add("spring.cloud.gateway.server.webflux.httpclient.response-timeout", () -> "1s");
	}

	@AfterAll
	static void stopService() {
		AI.stop();
	}

	@Test
	void passesEachEventOnAsItIsWrittenAndKeepsTheStreamOpen() throws Exception {
		String job = "4b0c6f43-27d1-4b8e-9a51-3f7d2c8e1a65";
		String authorization = "Bearer " + FakeAuthServer.instance().accessToken(UUID.randomUUID());

		long started = System.nanoTime();
		HttpResponse<Stream<String>> response = open(job, authorization);
		List<String> events = new ArrayList<>();
		AtomicReference<Duration> firstEventAfter = new AtomicReference<>();
		try (Stream<String> lines = response.body()) {
			lines.filter(line -> line.startsWith("event:")).forEach(line -> {
				firstEventAfter.compareAndSet(null, Duration.ofNanos(System.nanoTime() - started));
				events.add(line.substring("event:".length()).trim());
			});
		}
		Duration total = Duration.ofNanos(System.nanoTime() - started);

		assertThat(response.statusCode()).isEqualTo(200);
		assertThat(response.headers().firstValue("Content-Type")).hasValueSatisfying(
				type -> assertThat(type).startsWith("text/event-stream"));
		assertThat(events).containsExactly("queued", "done");
		// The first event arrived before the AI service wrote the second one, so it was not held back.
		assertThat(firstEventAfter.get()).isLessThan(PAUSE.minusMillis(500));
		assertThat(total).isGreaterThanOrEqualTo(PAUSE);
		// The AI service verifies the token itself, so it must arrive untouched, and sees the path without /api.
		assertThat(AI.lastPath.get()).isEqualTo("/ai/jobs/" + job + "/events");
		assertThat(AI.lastAuthorization.get()).isEqualTo(authorization);
	}

	@Test
	void waitsForAServiceSlowerThanTheResponseTimeoutOfTheOtherRoutes() throws Exception {
		String job = "9d3e1b7a-5c2f-4e8d-b6a4-0e1f2a3b4c50";

		HttpResponse<Stream<String>> response = open(job,
				"Bearer " + FakeAuthServer.instance().accessToken(UUID.randomUUID()));

		assertThat(response.statusCode()).isEqualTo(200);
		try (Stream<String> lines = response.body()) {
			assertThat(lines.filter(line -> line.startsWith("event:"))).hasSize(2);
		}
	}

	private HttpResponse<Stream<String>> open(String job, String authorization) throws Exception {
		HttpRequest request = HttpRequest.newBuilder(URI.create("http://localhost:" + port + "/api/ai/jobs/" + job
				+ "/events"))
				.header("Authorization", authorization)
				.header("Accept", "text/event-stream")
				.timeout(Duration.ofSeconds(20))
				.GET()
				.build();
		return HttpClient.newHttpClient().send(request, HttpResponse.BodyHandlers.ofLines());
	}

	/** Writes one event, waits, writes the terminal one and closes — like a job that takes a moment. */
	private static final class SlowEventStream {

		private final HttpServer server;
		private final Duration pause;
		final AtomicReference<String> lastPath = new AtomicReference<>();
		final AtomicReference<String> lastAuthorization = new AtomicReference<>();

		SlowEventStream(Duration pause) {
			this.pause = pause;
			try {
				this.server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
			}
			catch (IOException e) {
				throw new UncheckedIOException(e);
			}
			server.createContext("/", this::stream);
			server.start();
		}

		String baseUrl() {
			return "http://127.0.0.1:" + server.getAddress().getPort();
		}

		void stop() {
			server.stop(0);
		}

		private void stream(HttpExchange exchange) throws IOException {
			String path = exchange.getRequestURI().getPath();
			lastPath.set(path);
			lastAuthorization.set(exchange.getRequestHeaders().getFirst("Authorization"));
			try {
				// A job id ending in 0 stands for a service slow to answer at all, not just between events.
				if (path.endsWith("0/events")) {
					Thread.sleep(pause);
				}
				exchange.getResponseHeaders().add("Content-Type", "text/event-stream");
				exchange.getResponseHeaders().add("Cache-Control", "no-cache");
				exchange.sendResponseHeaders(200, 0);
				try (OutputStream body = exchange.getResponseBody()) {
					write(body, "id: 1\nevent: queued\ndata: {\"stage\":\"queued\"}\n\n");
					Thread.sleep(pause);
					write(body, "id: 2\nevent: done\ndata: {\"stage\":\"done\"}\n\n");
				}
			}
			catch (InterruptedException e) {
				Thread.currentThread().interrupt();
			}
			catch (IOException e) {
				// The gateway hung up (its timeout fired); nothing left to write to.
			}
			finally {
				exchange.close();
			}
		}

		private static void write(OutputStream body, String event) throws IOException {
			body.write(event.getBytes(StandardCharsets.UTF_8));
			body.flush();
		}
	}
}
