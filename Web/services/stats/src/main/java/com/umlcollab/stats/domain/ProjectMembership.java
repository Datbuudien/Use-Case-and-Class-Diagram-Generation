package com.umlcollab.stats.domain;

import java.util.UUID;

/** Who may see a project's usage: its members, whatever their role, as long as the project is not deleted. */
public interface ProjectMembership {

	/**
	 * @throws StatsExceptions.DependencyUnavailableException when the answer cannot be had; never read as "no"
	 */
	boolean isMember(UUID projectId, UUID userId);
}
