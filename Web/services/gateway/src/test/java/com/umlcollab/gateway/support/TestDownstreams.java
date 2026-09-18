package com.umlcollab.gateway.support;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.net.ServerSocket;
import java.util.List;
import org.springframework.test.context.DynamicPropertyRegistry;

/**
 * The services the gateway routes to during a test. Auth, project and statistics are answered by a recording server;
 * the AI service is deliberately left unreachable, which is exactly its state until a later milestone and lets the
 * tests check that an absent service is reported as such.
 */
public final class TestDownstreams {

	public static final FakeDownstream AUTH = new FakeDownstream();
	public static final FakeDownstream PROJECT = new FakeDownstream();
	public static final FakeDownstream STATS = new FakeDownstream();

	/** A port nobody listens on, so a connection attempt is refused straight away. */
	public static final int UNREACHABLE_PORT = closedPort();

	private TestDownstreams() {
	}

	public static void registerUrls(DynamicPropertyRegistry registry) {
		registry.add("JWKS_URL", () -> FakeAuthServer.instance().jwksUrl());
		registry.add("AUTH_URL", AUTH::baseUrl);
		registry.add("PROJECT_URL", PROJECT::baseUrl);
		registry.add("STATS_URL", STATS::baseUrl);
		registry.add("AI_URL", () -> "http://127.0.0.1:" + UNREACHABLE_PORT);
		registry.add("COLLAB_WS_URL", () -> "ws://127.0.0.1:" + UNREACHABLE_PORT);
	}

	/** Rate limiting is proven in its own test; everywhere else a limit would only make tests flaky. */
	public static void registerGenerousRateLimits(DynamicPropertyRegistry registry) {
		for (String route : List.of("AUTH", "PROJECT", "AI", "STATS")) {
			registry.add("RATE_" + route + "_PER_SECOND", () -> 1000);
			registry.add("RATE_" + route + "_BURST", () -> 2000);
		}
	}

	public static void resetAll() {
		AUTH.reset();
		PROJECT.reset();
		STATS.reset();
	}

	private static int closedPort() {
		try (ServerSocket socket = new ServerSocket(0)) {
			return socket.getLocalPort();
		}
		catch (IOException e) {
			throw new UncheckedIOException(e);
		}
	}
}
