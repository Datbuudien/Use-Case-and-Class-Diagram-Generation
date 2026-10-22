package com.umlcollab.stats.domain;

import java.time.Instant;
import java.time.LocalDate;
import java.time.ZoneId;
import java.time.temporal.ChronoUnit;
import java.util.ArrayList;
import java.util.List;

/**
 * Calendar days from {@code from} to {@code to}, both included, in the zone of the statistics. A call belongs to the
 * day on which it happened there, the same day the token quota counts it on.
 */
public record DateRange(LocalDate from, LocalDate to) {

	public DateRange {
		if (from.isAfter(to)) {
			throw new IllegalArgumentException("from is after to");
		}
	}

	public long days() {
		return ChronoUnit.DAYS.between(from, to) + 1;
	}

	/** The first instant of {@code from}. */
	public Instant start(ZoneId zone) {
		return from.atStartOfDay(zone).toInstant();
	}

	/** The first instant after {@code to}: the range is {@code [start, end)}. */
	public Instant end(ZoneId zone) {
		return to.plusDays(1).atStartOfDay(zone).toInstant();
	}

	/**
	 * Every period that has at least one day in the range, in order. The first and the last may be cut short by the
	 * range: a week report from a Wednesday counts that week from the Wednesday on.
	 */
	public List<LocalDate> periods(Granularity granularity) {
		List<LocalDate> periods = new ArrayList<>();
		for (LocalDate period = granularity.periodOf(from); !period.isAfter(to); period = granularity
			.nextPeriod(period)) {
			periods.add(period);
		}
		return periods;
	}
}
