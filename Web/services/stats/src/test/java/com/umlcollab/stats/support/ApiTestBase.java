package com.umlcollab.stats.support;

import com.umlcollab.stats.TestcontainersConfiguration;
import com.umlcollab.stats.application.IngestService;
import com.umlcollab.stats.domain.JobEventRecord;
import com.umlcollab.stats.domain.UsageRecord;
import com.umlcollab.stats.domain.UsageStatus;
import java.math.BigDecimal;
import java.time.Instant;
import java.time.ZoneId;
import java.util.Map;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.springframework.test.context.TestPropertySource;

/**
 * A running service on a random port, backed by Postgres, RabbitMQ and Redis containers, the fake auth service (key
 * set) and the fake project service (access check).
 *
 * <p>Every test class shares one database. Reports of one user or project only see that user's or project's rows,
 * which every test creates afresh; the admin overview sees everybody's, so each test that reads it keeps its calls
 * on calendar days that no other test uses.
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Import(TestcontainersConfiguration.class)
@TestPropertySource(properties = { "app.internal-token=" + FakeProjectServer.INTERNAL_TOKEN,
		"app.quota.default-daily-tokens=" + ApiTestBase.DEFAULT_LIMIT })
public abstract class ApiTestBase {

	protected static final long DEFAULT_LIMIT = 5000;
	protected static final ZoneId VIETNAM = ZoneId.of("Asia/Ho_Chi_Minh");

	protected final FakeAuthServer auth = FakeAuthServer.instance();

	protected final FakeProjectServer projects = FakeProjectServer.instance();

	@LocalServerPort
	protected int port;

	@Autowired
	protected IngestService ingest;

	protected HttpTestClient http;

	@DynamicPropertySource
	static void services(DynamicPropertyRegistry registry) {
		registry.add("spring.security.oauth2.resourceserver.jwt.jwk-set-uri", FakeAuthServer.instance()::jwksUrl);
		registry.add("app.project.base-url", FakeProjectServer.instance()::baseUrl);
		registry.add("app.auth.base-url", FakeAuthServer.instance()::baseUrl);
	}

	@BeforeEach
	void createClient() {
		http = new HttpTestClient(port);
		projects.reset();
		auth.restore();
	}

	protected Map<String, String> as(UUID userId) {
		return bearer(auth.accessToken(userId));
	}

	protected Map<String, String> asAdmin() {
		return bearer(auth.adminToken(UUID.randomUUID()));
	}

	protected static Map<String, String> bearer(String token) {
		return Map.of("Authorization", "Bearer " + token);
	}

	/** Stores a call the way the event listener does, daily totals included. */
	protected void record(Call call) {
		ingest.recordUsage(call.record());
	}

	protected void recordJobEnd(UUID jobId, String type, int repairRounds, Instant at) {
		ingest.recordJob(new JobEventRecord(UUID.randomUUID(), type, at, jobId, UUID.randomUUID(), UUID.randomUUID(),
				"generate", type.substring("ai.job.".length()), 1000L, 100, 50, repairRounds, null, null));
	}

	protected static Call call(UUID userId, String at) {
		return new Call(userId, Instant.parse(at));
	}

	/** One model call; the defaults are an ordinary first attempt that the model answered. */
	protected static final class Call {

		private final UUID userId;
		private final Instant at;
		private UUID projectId = UUID.randomUUID();
		private String model = "uml-ollama";
		private int attempt;
		private int tokensIn = 100;
		private int tokensOut = 50;
		private BigDecimal costUsd = BigDecimal.ZERO;
		private BigDecimal notionalCostUsd = new BigDecimal("0.001");
		private int latencyMs = 1000;
		private UsageStatus status = UsageStatus.OK;
		private boolean cacheHit;
		private boolean fallback;

		private Call(UUID userId, Instant at) {
			this.userId = userId;
			this.at = at;
		}

		public Call project(UUID value) {
			this.projectId = value;
			return this;
		}

		public Call model(String value) {
			this.model = value;
			return this;
		}

		public Call repair() {
			this.attempt = 1;
			return this;
		}

		public Call tokens(int in, int out) {
			this.tokensIn = in;
			this.tokensOut = out;
			return this;
		}

		public Call cost(String usd, String notionalUsd) {
			this.costUsd = new BigDecimal(usd);
			this.notionalCostUsd = new BigDecimal(notionalUsd);
			return this;
		}

		public Call latency(int value) {
			this.latencyMs = value;
			return this;
		}

		public Call status(UsageStatus value) {
			this.status = value;
			return this;
		}

		public Call cacheHit() {
			this.cacheHit = true;
			return this;
		}

		public Call fallback() {
			this.fallback = true;
			return this;
		}

		UsageRecord record() {
			return new UsageRecord(UUID.randomUUID(), at, userId, projectId, UUID.randomUUID(),
					attempt > 0 ? "repair" : "class", attempt, "uml-default", model, tokensIn, tokensOut, costUsd,
					notionalCostUsd, latencyMs, status, status == UsageStatus.OK ? "accepted" : null, cacheHit,
					fallback, status == UsageStatus.OK ? null : "model." + status.wire());
		}
	}
}
