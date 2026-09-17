package com.umlcollab.project.application;

import com.umlcollab.project.domain.Project;
import com.umlcollab.project.domain.ProjectAction;
import com.umlcollab.project.domain.ProjectExceptions.ForbiddenException;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import com.umlcollab.project.domain.ProjectMember;
import com.umlcollab.project.domain.ProjectMemberRepository;
import com.umlcollab.project.domain.ProjectRepository;
import com.umlcollab.project.domain.ProjectRole;
import java.util.Optional;
import java.util.UUID;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/**
 * The single gate in front of every project use case. A caller who is not a member cannot tell a project they may
 * not see from one that does not exist: both answer 404.
 */
@Service
public class ProjectAccessService {

	private final ProjectRepository projects;
	private final ProjectMemberRepository members;

	ProjectAccessService(ProjectRepository projects, ProjectMemberRepository members) {
		this.projects = projects;
		this.members = members;
	}

	@Transactional(readOnly = true)
	public ProjectAccess require(UUID projectId, UUID userId, ProjectAction action) {
		Project project = projects.findByIdAndDeletedAtIsNull(projectId)
				.orElseThrow(() -> new NotFoundException("project"));
		ProjectRole role = roleOf(projectId, userId).orElseThrow(() -> new NotFoundException("project"));
		if (!action.allowedFor(role)) {
			throw new ForbiddenException("This action needs the %s role".formatted(action.minimum().api()));
		}
		return new ProjectAccess(project, role);
	}

	@Transactional(readOnly = true)
	public Optional<ProjectRole> roleOf(UUID projectId, UUID userId) {
		return members.findByIdProjectIdAndIdUserId(projectId, userId).map(ProjectMember::role);
	}

	/** Same answer, but a deleted project grants nothing: what the internal access endpoint reports. */
	@Transactional(readOnly = true)
	public Optional<ProjectRole> roleOnLiveProject(UUID projectId, UUID userId) {
		return projects.findByIdAndDeletedAtIsNull(projectId).flatMap(project -> roleOf(project.id(), userId));
	}

	/** The project and the role of the caller on it, so a use case never has to load either again. */
	public record ProjectAccess(Project project, ProjectRole role) {
	}
}
