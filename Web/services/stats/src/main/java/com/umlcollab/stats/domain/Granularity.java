package com.umlcollab.stats.domain;

import java.time.DayOfWeek;
import java.time.LocalDate;
import java.time.temporal.TemporalAdjusters;
import java.util.Arrays;
import java.util.Optional;

/**
 * How finely a usage report is cut. A period is named by its first day: the day itself, the Monday of its ISO week
 * (as Postgres' {@code date_trunc('week', …)} counts weeks), or the first of its month.
 */
public enum Granularity {

	DAY("day"), WEEK("week"), MONTH("month");

	private final String wire;

	Granularity(String wire) {
		this.wire = wire;
	}

	/** The name in the API, which is also the field name of Postgres' {@code date_trunc}. */
	public String wire() {
		return wire;
	}

	public static Optional<Granularity> fromWire(String value) {
		return Arrays.stream(values()).filter(g -> g.wire.equals(value)).findFirst();
	}

	/** The first day of the period that contains {@code day}. */
	public LocalDate periodOf(LocalDate day) {
		return switch (this) {
			case DAY -> day;
			case WEEK -> day.with(TemporalAdjusters.previousOrSame(DayOfWeek.MONDAY));
			case MONTH -> day.withDayOfMonth(1);
		};
	}

	public LocalDate nextPeriod(LocalDate period) {
		return switch (this) {
			case DAY -> period.plusDays(1);
			case WEEK -> period.plusWeeks(1);
			case MONTH -> period.plusMonths(1);
		};
	}

	/** Where a report ending on {@code to} starts when the caller names no start: 30 days, 12 weeks or 12 months. */
	public LocalDate defaultFrom(LocalDate to) {
		return switch (this) {
			case DAY -> to.minusDays(29);
			case WEEK -> periodOf(to).minusWeeks(11);
			case MONTH -> periodOf(to).minusMonths(11);
		};
	}
}
