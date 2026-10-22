package com.umlcollab.stats.application;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.DateRange;
import com.umlcollab.stats.domain.Granularity;
import com.umlcollab.stats.domain.StatsExceptions.InvalidRequestException;
import java.time.Clock;
import java.time.LocalDate;
import java.time.ZoneId;
import org.springframework.stereotype.Component;

/** Turns the optional {@code from}/{@code to} of a request into the calendar days a report covers. */
@Component
class ReportPeriods {

	private final Clock clock;
	private final ZoneId zone;
	private final int maxDays;

	ReportPeriods(Clock clock, AppProperties properties) {
		this.clock = clock;
		this.zone = properties.zone();
		this.maxDays = properties.report().maxDays();
	}

	ZoneId zone() {
		return zone;
	}

	/** Missing ends: up to today, from {@link Granularity#defaultFrom} on. */
	DateRange resolve(Granularity granularity, LocalDate from, LocalDate to) {
		LocalDate end = to != null ? to : today();
		LocalDate start = from != null ? from : granularity.defaultFrom(end);
		if (start.isAfter(end)) {
			throw new InvalidRequestException("from must not be after to");
		}
		DateRange range = new DateRange(start, end);
		if (range.days() > maxDays) {
			throw new InvalidRequestException("A report covers at most %d days".formatted(maxDays));
		}
		return range;
	}

	LocalDate today() {
		return LocalDate.now(clock.withZone(zone));
	}
}
