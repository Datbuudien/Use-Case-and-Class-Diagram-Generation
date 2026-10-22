package com.umlcollab.stats.api;

import com.umlcollab.stats.domain.Granularity;
import com.umlcollab.stats.domain.StatsExceptions.InvalidRequestException;

final class ReportParams {

	private ReportParams() {
	}

	static Granularity granularity(String value) {
		return Granularity.fromWire(value)
			.orElseThrow(() -> new InvalidRequestException("granularity is one of day, week, month"));
	}
}
