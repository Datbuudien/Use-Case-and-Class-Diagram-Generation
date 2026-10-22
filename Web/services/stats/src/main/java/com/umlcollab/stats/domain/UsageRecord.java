package com.umlcollab.stats.domain;

import java.math.BigDecimal;
import java.time.Instant;
import java.util.UUID;

/** One model call, as announced by the AI service in `usage.recorded`. */
public record UsageRecord(UUID eventId, Instant occurredAt, UUID userId, UUID projectId, UUID jobId, String step,
		int attempt, String requestedModel, String model, int tokensIn, int tokensOut, BigDecimal costUsd,
		BigDecimal notionalCostUsd, int latencyMs, UsageStatus status, String outcome, boolean cacheHit,
		boolean fallback, String errorCode) {

	/** The call itself failed (error or timeout), as opposed to a model that answered something unusable. */
	public boolean failed() {
		return status != UsageStatus.OK;
	}

	/**
	 * Tokens the call consumed. An answer from LiteLLM's cache reports the tokens of the original call but computed
	 * nothing, so it is not charged — the same rule as the token quota and the notional cost.
	 */
	public int chargedTokensIn() {
		return cacheHit ? 0 : tokensIn;
	}

	public int chargedTokensOut() {
		return cacheHit ? 0 : tokensOut;
	}
}
