package com.umlcollab.stats.domain;

/**
 * AI jobs that ended in a period, counted once each by their final event.
 *
 * @param repaired ended jobs that needed at least one repair round
 */
public record JobCounts(long succeeded, long failed, long cancelled, long repaired) {

	public long finished() {
		return succeeded + failed + cancelled;
	}
}
