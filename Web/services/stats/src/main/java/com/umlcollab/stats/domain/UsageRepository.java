package com.umlcollab.stats.domain;

import java.time.LocalDate;

public interface UsageRepository {

	/** @return false when an event with the same id is already stored. */
	boolean insertUsage(UsageRecord usage);

	/** Adds one call to the totals of its day, user and model. */
	void addToDaily(LocalDate day, UsageRecord usage);

	/** @return false when an event with the same id is already stored. */
	boolean insertJobEvent(JobEventRecord job);
}
