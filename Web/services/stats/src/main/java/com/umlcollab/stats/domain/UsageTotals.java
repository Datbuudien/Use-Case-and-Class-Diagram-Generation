package com.umlcollab.stats.domain;

import java.math.BigDecimal;

/**
 * Sums over model calls, under the rules of the daily table: every call is a request, tokens of calls answered from
 * LiteLLM's cache are not counted (as the quota does not count them), errors are calls that ended in error or
 * timeout.
 */
public record UsageTotals(long requests, long tokensIn, long tokensOut, BigDecimal costUsd,
		BigDecimal notionalCostUsd, long errors) {

	public static final UsageTotals ZERO = new UsageTotals(0, 0, 0, BigDecimal.ZERO, BigDecimal.ZERO, 0);

	public UsageTotals plus(UsageTotals other) {
		return new UsageTotals(requests + other.requests, tokensIn + other.tokensIn, tokensOut + other.tokensOut,
				costUsd.add(other.costUsd), notionalCostUsd.add(other.notionalCostUsd), errors + other.errors);
	}
}
