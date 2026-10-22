package com.umlcollab.stats.api;

import static org.assertj.core.api.Assertions.assertThat;

import com.umlcollab.stats.support.ApiTestBase;
import com.umlcollab.stats.support.HttpTestClient.Response;
import java.time.LocalDate;
import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.JsonNode;

/** A user's own usage. 2031-06-01 is a Sunday, 2031-06-02 a Monday. */
class MyUsageApiIT extends ApiTestBase {

	private UUID user;

	@BeforeEach
	void seed() {
		user = UUID.randomUUID();
		// 17:30 UTC on 1 June is 00:30 on 2 June in Vietnam.
		record(call(user, "2031-06-01T17:30:00Z").tokens(100, 10));
		record(call(user, "2031-06-02T09:00:00Z").tokens(200, 20).cost("0", "0.002"));
		record(call(user, "2031-06-02T09:05:00Z").tokens(999, 999).cacheHit());
		record(call(user, "2031-06-03T09:00:00Z").tokens(300, 30));
		record(call(user, "2031-06-10T09:00:00Z").tokens(400, 40));
		record(call(user, "2031-07-01T09:00:00Z").tokens(500, 50));
		// Somebody else, on the same days.
		record(call(UUID.randomUUID(), "2031-06-02T09:00:00Z").tokens(7777, 7777));
	}

	@Test
	void listsEveryDayOfTheRangeWithTheCallsOfThatVietnameseDay() {
		Response response = http.get("/stats/me/usage?granularity=day&from=2031-06-01&to=2031-06-10", as(user));

		assertThat(response.status()).as(response.body()).isEqualTo(200);
		JsonNode body = response.json();
		assertThat(body.path("granularity").asString()).isEqualTo("day");
		assertThat(body.path("zone").asString()).isEqualTo("Asia/Ho_Chi_Minh");
		JsonNode points = body.path("points");
		assertThat(points).hasSize(10);
		assertThat(periods(points)).startsWith("2031-06-01", "2031-06-02", "2031-06-03").endsWith("2031-06-10");
		assertThat(points.get(0).path("requests").asLong()).as("nothing happened on 1 June in Vietnam").isZero();
		JsonNode second = points.get(1);
		// 00:30, 09:00 and the cache hit; the cache hit's tokens are not counted.
		assertThat(second.path("requests").asLong()).isEqualTo(3);
		assertThat(second.path("tokensIn").asLong()).isEqualTo(300);
		assertThat(second.path("tokensOut").asLong()).isEqualTo(30);
		assertThat(second.path("notionalCostUsd").decimalValue()).isEqualByComparingTo("0.004");
		JsonNode totals = body.path("totals");
		assertThat(totals.path("requests").asLong()).isEqualTo(5);
		assertThat(totals.path("tokensIn").asLong()).isEqualTo(1000);
	}

	@Test
	void groupsByIsoWeekStartingOnMonday() {
		JsonNode body = http.get("/stats/me/usage?granularity=week&from=2031-06-01&to=2031-06-10", as(user)).json();

		JsonNode points = body.path("points");
		// Sunday 1 June belongs to the week of Monday 26 May.
		assertThat(periods(points)).containsExactly("2031-05-26", "2031-06-02", "2031-06-09");
		assertThat(tokensIn(points)).containsExactly(0L, 600L, 400L);
	}

	@Test
	void groupsByMonthWithinTheRange() {
		JsonNode body = http.get("/stats/me/usage?granularity=month&from=2031-06-03&to=2031-07-31", as(user))
			.json();

		JsonNode points = body.path("points");
		assertThat(periods(points)).containsExactly("2031-06-01", "2031-07-01");
		// June only from the 3rd on: the calls of the 2nd are outside the range.
		assertThat(tokensIn(points)).containsExactly(700L, 500L);
	}

	@Test
	void endsTodayWhenNoRangeIsGiven() {
		JsonNode body = http.get("/stats/me/usage", as(user)).json();

		LocalDate today = LocalDate.now(VIETNAM);
		assertThat(body.path("granularity").asString()).isEqualTo("day");
		assertThat(body.path("points")).hasSize(30);
		assertThat(body.path("to").asString()).isEqualTo(today.toString());
		assertThat(body.path("points").get(29).path("period").asString()).isEqualTo(today.toString());
	}

	@Test
	void refusesWhatIsNotAReport() {
		assertThat(http.get("/stats/me/usage?granularity=hour", as(user)).problemCode()).isEqualTo("invalid-request");
		assertThat(http.get("/stats/me/usage?from=2031-06-10&to=2031-06-01", as(user)).problemCode())
			.isEqualTo("invalid-request");
		assertThat(http.get("/stats/me/usage?from=2030-01-01&to=2031-06-01", as(user)).status()).isEqualTo(400);
		Response notADate = http.get("/stats/me/usage?from=yesterday", as(user));
		assertThat(notADate.status()).isEqualTo(400);
		assertThat(notADate.problemCode()).isEqualTo("validation");
	}

	private static List<String> periods(JsonNode points) {
		List<String> periods = new ArrayList<>();
		points.forEach(point -> periods.add(point.path("period").asString()));
		return periods;
	}

	private static List<Long> tokensIn(JsonNode points) {
		List<Long> tokens = new ArrayList<>();
		points.forEach(point -> tokens.add(point.path("tokensIn").asLong()));
		return tokens;
	}
}
