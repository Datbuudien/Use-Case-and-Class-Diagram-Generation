package com.umlcollab.stats.infra.amqp;

import com.umlcollab.stats.domain.JobEventRecord;
import com.umlcollab.stats.domain.UsageRecord;
import java.util.UUID;

/** What a message on the stats queue turned out to be. */
sealed interface IncomingEvent {

	record Usage(UsageRecord usage) implements IncomingEvent {
	}

	record Job(JobEventRecord job) implements IncomingEvent {
	}

	/**
	 * A well-formed envelope of a type this service does not count (yet). Acknowledged and dropped: the bindings are
	 * wildcards, and a publisher adding a new event must not fill the dead letter queue.
	 */
	record Unknown(UUID eventId, String type) implements IncomingEvent {
	}
}
