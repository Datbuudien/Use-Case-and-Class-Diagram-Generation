package com.umlcollab.stats.application;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.JobEventRecord;
import com.umlcollab.stats.domain.UsageRecord;
import com.umlcollab.stats.domain.UsageRepository;
import java.time.LocalDate;
import java.time.ZoneId;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * Stores events exactly once. The event row and the daily totals change in one transaction, and the totals only
 * change when the event row was new: a redelivery — or two copies racing each other, the second waits on the unique
 * key of the first — leaves both untouched.
 */
@Service
public class IngestService {

	public enum Result {
		STORED, DUPLICATE
	}

	private final UsageRepository repository;
	private final ZoneId zone;

	public IngestService(UsageRepository repository, AppProperties properties) {
		this.repository = repository;
		this.zone = properties.zone();
	}

	@Transactional
	public Result recordUsage(UsageRecord usage) {
		if (!repository.insertUsage(usage)) {
			return Result.DUPLICATE;
		}
		repository.addToDaily(dayOf(usage), usage);
		return Result.STORED;
	}

	@Transactional
	public Result recordJob(JobEventRecord job) {
		return repository.insertJobEvent(job) ? Result.STORED : Result.DUPLICATE;
	}

	/** The calendar day the call belongs to: when it happened, in the zone of the quota. */
	LocalDate dayOf(UsageRecord usage) {
		return usage.occurredAt().atZone(zone).toLocalDate();
	}
}
