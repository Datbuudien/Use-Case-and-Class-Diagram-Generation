package com.umlcollab.stats.domain;

import java.time.Instant;
import java.util.UUID;

/** One status change of an AI job (`ai.job.queued|running|succeeded|failed|cancelled`). */
public record JobEventRecord(UUID eventId, String type, Instant occurredAt, UUID jobId, UUID userId, UUID projectId,
		String task, String status, Long durationMs, long totalTokensIn, long totalTokensOut, int repairRounds,
		String errorCode, Integer warningCount) {
}
