package com.umlcollab.stats.api;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.within;

import com.umlcollab.stats.domain.UsageStatus;
import com.umlcollab.stats.support.ApiTestBase;
import com.umlcollab.stats.support.HttpTestClient.Response;
import java.time.Instant;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import java.util.stream.IntStream;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;

/**
 * The platform overview. Each test keeps its calls on days of 2031 that no other test uses, because the overview
 * reads every user's calls.
 */
class AdminOverviewApiIT extends ApiTestBase {

	private static final double EPSILON = 1e-9;

	/**
	 * Latencies chosen so the percentiles can be worked out by hand with the definition of percentile_cont: sort the
	 * n values, take position p·(n−1), interpolate linearly between its two neighbours.
	 */
	@Test
	void computesLatencyPercentilesPerModelAtQueryTime() {
		UUID user = UUID.randomUUID();
		// pct-a: 100, 200, …, 1000 ms, answered. The first one at the very first instant of the Vietnamese day.
		record(call(user, "2031-03-03T17:00:00Z").model("pct-a").latency(100));
		for (int ms = 200; ms <= 900; ms += 100) {
			record(call(user, "2031-03-04T03:00:00Z").model("pct-a").latency(ms));
		}
		record(call(user, "2031-03-04T16:59:59Z").model("pct-a").latency(1000).repair());
		// Not latency samples: an answer from the cache, and a call that timed out.
		record(call(user, "2031-03-04T04:00:00Z").model("pct-a").latency(5).cacheHit());
		record(call(user, "2031-03-04T04:00:00Z").model("pct-a").latency(180_000).status(UsageStatus.TIMEOUT));
		// pct-b, the fallback model: 40, 10, 30, 20 ms.
		for (int ms : List.of(40, 10, 30, 20)) {
			record(call(user, "2031-03-04T05:00:00Z").model("pct-b").latency(ms).fallback());
		}
		// Outside the range: 00:00 on the next Vietnamese day, and the last instant of the day before.
		record(call(user, "2031-03-04T17:00:00Z").model("pct-a").latency(99_999));
		record(call(user, "2031-03-03T16:59:59Z").model("pct-a").latency(99_999));

		Response response = http.get("/stats/admin/overview?from=2031-03-04&to=2031-03-04", asAdmin());

		assertThat(response.status()).as(response.body()).isEqualTo(200);
		JsonNode body = response.json();
		JsonNode a = model(body, "pct-a");
		assertThat(a.path("latencySamples").asLong()).isEqualTo(10);
		// p50: position 4.5 between 500 and 600; p95: position 8.55 between 900 and 1000.
		assertThat(a.path("latencyP50Ms").asDouble()).isCloseTo(550.0, within(EPSILON));
		assertThat(a.path("latencyP95Ms").asDouble()).isCloseTo(955.0, within(EPSILON));
		assertThat(a.path("latencyP50Ms").asDouble())
			.isCloseTo(percentileCont(0.5, IntStream.rangeClosed(1, 10).map(i -> i * 100).boxed().toList()),
					within(EPSILON));

		JsonNode b = model(body, "pct-b");
		// Sorted 10, 20, 30, 40. p50: position 1.5 → 25; p95: position 2.85 → 30 + 0.85·10.
		assertThat(b.path("latencyP50Ms").asDouble()).isCloseTo(25.0, within(EPSILON));
		assertThat(b.path("latencyP95Ms").asDouble()).isCloseTo(38.5, within(EPSILON));

		// All models: 10, 20, 30, 40, 100, …, 1000. p50: position 6.5 → 350; p95: position 12.35 → 935.
		JsonNode all = body.path("allModels");
		assertThat(all.path("model").isNull()).isTrue();
		assertThat(all.path("latencySamples").asLong()).isEqualTo(14);
		assertThat(all.path("latencyP50Ms").asDouble()).isCloseTo(350.0, within(EPSILON));
		assertThat(all.path("latencyP95Ms").asDouble()).isCloseTo(935.0, within(EPSILON));
		List<Integer> answered = new ArrayList<>(List.of(10, 20, 30, 40));
		IntStream.rangeClosed(1, 10).forEach(i -> answered.add(i * 100));
		assertThat(all.path("latencyP95Ms").asDouble()).isCloseTo(percentileCont(0.95, answered), within(EPSILON));
	}

	@Test
	void ratesCountEveryCallOfThePeriod() {
		UUID user = UUID.randomUUID();
		String day = "2031-03-11T03:00:00Z";
		record(call(user, day).model("rate-a"));
		record(call(user, day).model("rate-a").repair());
		record(call(user, day).model("rate-a").cacheHit());
		record(call(user, day).model("rate-a").status(UsageStatus.ERROR).latency(5));
		record(call(user, day).model("rate-b").fallback());
		record(call(user, day).model("rate-b").fallback().repair());
		record(call(user, day).model("rate-b").status(UsageStatus.TIMEOUT));
		record(call(user, day).model("rate-b"));

		JsonNode body = http.get("/stats/admin/overview?from=2031-03-11&to=2031-03-11", asAdmin()).json();

		JsonNode all = body.path("allModels");
		assertThat(all.path("calls").asLong()).isEqualTo(8);
		assertThat(all.path("errorRate").asDouble()).isCloseTo(2 / 8.0, within(EPSILON));
		assertThat(all.path("repairRate").asDouble()).isCloseTo(2 / 8.0, within(EPSILON));
		assertThat(all.path("fallbackRate").asDouble()).isCloseTo(2 / 8.0, within(EPSILON));
		assertThat(all.path("cacheHitRate").asDouble()).isCloseTo(1 / 8.0, within(EPSILON));
		JsonNode a = model(body, "rate-a");
		assertThat(a.path("calls").asLong()).isEqualTo(4);
		assertThat(a.path("errorRate").asDouble()).isCloseTo(0.25, within(EPSILON));
		assertThat(a.path("fallbackRate").asDouble()).isZero();
		// Tokens of the cache hit are not counted: 3 calls of 100 in and 50 out.
		assertThat(a.path("tokensIn").asLong()).isEqualTo(300);
		assertThat(a.path("tokensOut").asLong()).isEqualTo(150);
		assertThat(model(body, "rate-b").path("fallbackRate").asDouble()).isCloseTo(0.5, within(EPSILON));
		assertThat(body.path("byModel").get(0).path("model").asString()).as("busiest model first")
			.isIn("rate-a", "rate-b");
	}

	@Test
	void totalsRankUsersByTokensAndCountJobsOnceEach() {
		UUID heavy = auth.account("heavy-" + System.nanoTime() + "@uml.local");
		UUID light = UUID.randomUUID();
		String day = "2031-03-18T03:00:00Z";
		record(call(heavy, day).tokens(1000, 500).cost("0", "0.25"));
		record(call(heavy, day).tokens(2000, 500).cost("0.5", "0.25"));
		record(call(light, day).tokens(10, 5));
		record(call(light, day).tokens(10, 5));
		record(call(light, day).tokens(10, 5).status(UsageStatus.ERROR));
		UUID succeeded = UUID.randomUUID();
		recordJobEnd(succeeded, "ai.job.succeeded", 1, Instant.parse(day));
		// The same job ended twice in the events (republished under a new event id): still one job.
		recordJobEnd(succeeded, "ai.job.succeeded", 1, Instant.parse(day));
		recordJobEnd(UUID.randomUUID(), "ai.job.succeeded", 0, Instant.parse(day));
		recordJobEnd(UUID.randomUUID(), "ai.job.failed", 2, Instant.parse(day));
		recordJobEnd(UUID.randomUUID(), "ai.job.cancelled", 0, Instant.parse(day));

		JsonNode body = http.get("/stats/admin/overview?from=2031-03-18&to=2031-03-18", asAdmin()).json();

		JsonNode totals = body.path("totals");
		assertThat(totals.path("requests").asLong()).isEqualTo(5);
		assertThat(totals.path("tokensIn").asLong()).isEqualTo(3030);
		assertThat(totals.path("tokensOut").asLong()).isEqualTo(1015);
		assertThat(totals.path("costUsd").decimalValue()).isEqualByComparingTo("0.5");
		assertThat(totals.path("notionalCostUsd").decimalValue()).isEqualByComparingTo("0.503");
		assertThat(totals.path("errors").asLong()).isEqualTo(1);
		assertThat(totals.path("activeUsers").asLong()).isEqualTo(2);
		JsonNode top = body.path("topUsers");
		assertThat(top).hasSize(2);
		assertThat(top.get(0).path("userId").asString()).isEqualTo(heavy.toString());
		// Named by email for the administrator; an account the directory does not know has none.
		assertThat(top.get(0).path("email").asString()).startsWith("heavy-");
		assertThat(top.get(1).path("email").isNull()).isTrue();
		assertThat(top.get(0).path("tokensIn").asLong()).isEqualTo(3000);
		assertThat(top.get(1).path("userId").asString()).isEqualTo(light.toString());
		assertThat(top.get(1).path("requests").asLong()).isEqualTo(3);
		JsonNode jobs = body.path("jobs");
		assertThat(jobs.path("finished").asLong()).isEqualTo(4);
		assertThat(jobs.path("succeeded").asLong()).isEqualTo(2);
		assertThat(jobs.path("failed").asLong()).isEqualTo(1);
		assertThat(jobs.path("cancelled").asLong()).isEqualTo(1);
		assertThat(jobs.path("repaired").asLong()).isEqualTo(2);
		assertThat(jobs.path("failureRate").asDouble()).isCloseTo(0.25, within(EPSILON));
		assertThat(jobs.path("repairedRate").asDouble()).isCloseTo(0.5, within(EPSILON));
	}

	@Test
	void anEmptyPeriodHasNoRatesRatherThanZeroes() {
		Response response = http.get("/stats/admin/overview?from=2031-02-01&to=2031-02-02", asAdmin());

		assertThat(response.status()).isEqualTo(200);
		JsonNode body = response.json();
		assertThat(body.path("totals").path("requests").asLong()).isZero();
		assertThat(body.path("allModels").path("calls").asLong()).isZero();
		assertThat(body.path("allModels").path("errorRate").isNull()).isTrue();
		assertThat(body.path("allModels").path("latencyP95Ms").isNull()).isTrue();
		assertThat(body.path("byModel")).isEmpty();
		assertThat(body.path("topUsers")).isEmpty();
		assertThat(body.path("jobs").path("failureRate").isNull()).isTrue();
	}

	@Test
	void coversTheLastThirtyDaysUnlessToldOtherwise() {
		JsonNode body = http.get("/stats/admin/overview", asAdmin()).json();

		LocalDate today = LocalDate.now(VIETNAM);
		assertThat(body.path("to").asString()).isEqualTo(today.toString());
		assertThat(body.path("from").asString()).isEqualTo(today.minusDays(29).toString());
		assertThat(body.path("zone").asString()).isEqualTo("Asia/Ho_Chi_Minh");
	}

	@Test
	void refusesAPeriodLongerThanAYear() {
		Response response = http.get("/stats/admin/overview?from=2030-01-01&to=2031-01-02", asAdmin());

		assertThat(response.status()).isEqualTo(400);
		assertThat(response.problemCode()).isEqualTo("invalid-request");
	}

	private static JsonNode model(JsonNode overview, String model) {
		for (JsonNode entry : overview.path("byModel")) {
			if (model.equals(entry.path("model").asString())) {
				return entry;
			}
		}
		throw new AssertionError("no entry for model " + model + " in " + overview);
	}

	/** percentile_cont as Postgres defines it, to check the hand-worked numbers against. */
	private static double percentileCont(double fraction, List<Integer> values) {
		List<Integer> sorted = values.stream().sorted().toList();
		double position = fraction * (sorted.size() - 1);
		int below = (int) Math.floor(position);
		int above = (int) Math.ceil(position);
		return sorted.get(below) + (position - below) * (sorted.get(above) - sorted.get(below));
	}
}
