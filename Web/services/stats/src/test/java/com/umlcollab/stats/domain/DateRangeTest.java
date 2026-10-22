package com.umlcollab.stats.domain;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import org.junit.jupiter.api.Test;

class DateRangeTest {

	private static final ZoneId VIETNAM = ZoneId.of("Asia/Ho_Chi_Minh");

	@Test
	void coversWholeVietnameseDays() {
		DateRange range = new DateRange(LocalDate.parse("2031-06-02"), LocalDate.parse("2031-06-03"));

		assertThat(range.days()).isEqualTo(2);
		assertThat(range.start(VIETNAM)).isEqualTo(Instant.parse("2031-06-01T17:00:00Z"));
		assertThat(range.end(VIETNAM)).isEqualTo(Instant.parse("2031-06-03T17:00:00Z"));
	}

	@Test
	void listsThePeriodsTheRangeTouches() {
		// Sunday 1 June to Tuesday 10 June 2031.
		DateRange range = new DateRange(LocalDate.parse("2031-06-01"), LocalDate.parse("2031-06-10"));

		assertThat(range.periods(Granularity.DAY)).hasSize(10);
		assertThat(range.periods(Granularity.WEEK)).extracting(LocalDate::toString)
			.containsExactly("2031-05-26", "2031-06-02", "2031-06-09");
		assertThat(range.periods(Granularity.MONTH)).extracting(LocalDate::toString).containsExactly("2031-06-01");
	}

	@Test
	void monthsRunOverTheYearEnd() {
		DateRange range = new DateRange(LocalDate.parse("2030-11-15"), LocalDate.parse("2031-02-01"));

		assertThat(range.periods(Granularity.MONTH)).extracting(LocalDate::toString)
			.containsExactly("2030-11-01", "2030-12-01", "2031-01-01", "2031-02-01");
	}

	@Test
	void defaultsToThirtyDaysTwelveWeeksOrTwelveMonths() {
		LocalDate to = LocalDate.parse("2031-06-10");

		assertThat(new DateRange(Granularity.DAY.defaultFrom(to), to).periods(Granularity.DAY)).hasSize(30);
		assertThat(new DateRange(Granularity.WEEK.defaultFrom(to), to).periods(Granularity.WEEK)).hasSize(12);
		assertThat(new DateRange(Granularity.MONTH.defaultFrom(to), to).periods(Granularity.MONTH)).hasSize(12);
	}

	@Test
	void cannotEndBeforeItStarts() {
		assertThatThrownBy(() -> new DateRange(LocalDate.parse("2031-06-02"), LocalDate.parse("2031-06-01")))
			.isInstanceOf(IllegalArgumentException.class);
	}
}
