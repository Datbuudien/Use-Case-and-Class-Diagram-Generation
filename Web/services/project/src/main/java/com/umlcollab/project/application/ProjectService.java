package com.umlcollab.project.application;

import com.umlcollab.project.application.ProjectAccessService.ProjectAccess;
import com.umlcollab.project.domain.MemberProject;
import com.umlcollab.project.domain.Project;
import com.umlcollab.project.domain.ProjectAction;
import com.umlcollab.project.domain.ProjectExceptions.InvalidRequestException;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import com.umlcollab.project.domain.ProjectMember;
import com.umlcollab.project.domain.ProjectMemberRepository;
import com.umlcollab.project.domain.ProjectRepository;
import com.umlcollab.project.domain.ProjectRole;
import com.umlcollab.project.infra.collab.CollabClient;
import java.time.Clock;
import java.time.Instant;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Creating, listing, renaming and deleting projects, and managing who is a member of them. */
@Service
public class ProjectService {

	private final ProjectRepository projects;
	private final ProjectMemberRepository members;
	private final ProjectAccessService access;
	private final ApplicationEventPublisher events;
	private final Clock clock;
	private final CollabClient collab;

	ProjectService(ProjectRepository projects, ProjectMemberRepository members, ProjectAccessService access,
			ApplicationEventPublisher events, Clock clock, CollabClient collab) {
		this.projects = projects;
		this.members = members;
		this.access = access;
		this.events = events;
		this.clock = clock;
		this.collab = collab;
	}

	/**
	 * Projects the user owns and projects shared with them, most recently changed first. An edit of the diagrams is a
	 * change too, and only the collaboration service knows when that was. Not transactional on purpose: no database
	 * connection is held while it is being asked.
	 */
	public List<MemberProject> listForUser(UUID userId) {
		List<MemberProject> found = projects.findAllForMember(userId);
		Map<UUID, Instant> edited = collab.documentTimes(found.stream().map(MemberProject::id).toList());
		return found.stream()
				.map(project -> project.editedAt(edited.get(project.id())))
				.sorted(Comparator.comparing(MemberProject::updatedAt).reversed())
				.toList();
	}

	@Transactional
	public MemberProject create(UUID ownerId, String name) {
		Instant now = clock.instant();
		Project project = projects.save(new Project(name, ownerId, now));
		members.save(new ProjectMember(project.id(), ownerId, ProjectRole.OWNER, now));
		return summary(project, ProjectRole.OWNER);
	}

	@Transactional(readOnly = true)
	public ProjectDetail get(UUID projectId, UUID userId) {
		ProjectAccess granted = access.require(projectId, userId, ProjectAction.READ);
		return new ProjectDetail(granted.project(), granted.role(), membersOf(projectId));
	}

	@Transactional
	public MemberProject rename(UUID projectId, UUID userId, String name) {
		ProjectAccess granted = access.require(projectId, userId, ProjectAction.RENAME);
		granted.project().rename(name, clock.instant());
		return summary(granted.project(), granted.role());
	}

	/**
	 * Soft delete: the row stays for support questions while every read filters it out. Collaboration documents and
	 * snapshots are removed by the collaboration service when it receives the event.
	 */
	@Transactional
	public void delete(UUID projectId, UUID userId) {
		ProjectAccess granted = access.require(projectId, userId, ProjectAction.DELETE);
		Instant now = clock.instant();
		granted.project().softDelete(now);
		events.publishEvent(new ProjectDeletedEvent(projectId, granted.project().ownerId(), now));
	}

	@Transactional(readOnly = true)
	public List<ProjectMember> membersOf(UUID projectId) {
		return members.findByIdProjectIdOrderByCreatedAtAsc(projectId);
	}

	@Transactional
	public ProjectMember changeMemberRole(UUID projectId, UUID actorId, UUID memberId, ProjectRole role) {
		ProjectAccess granted = access.require(projectId, actorId, ProjectAction.MANAGE_MEMBERS);
		ProjectMember member = member(projectId, memberId);
		ProjectRole previous = member.role();
		if (previous == ProjectRole.OWNER && role != ProjectRole.OWNER) {
			requireAnotherOwner(projectId, "A project cannot be left without an owner");
		}
		Instant now = clock.instant();
		member.changeRole(role, now);
		keepOwnerPointer(granted.project(), now);
		if (!role.atLeast(previous)) {
			// Weaker than before: the socket they have open still carries the old role until they reconnect.
			events.publishEvent(new ProjectAccessRevokedEvent(projectId, memberId));
		}
		return member;
	}

	/**
	 * Owners remove anyone; everybody else may remove themselves, which is how a member leaves a project. A member
	 * who is already editing has their sockets closed once this has committed, and the ticket they would reconnect
	 * with is minted from the membership that no longer exists.
	 */
	@Transactional
	public void removeMember(UUID projectId, UUID actorId, UUID memberId) {
		boolean leaving = actorId.equals(memberId);
		ProjectAccess granted = access.require(projectId, actorId,
				leaving ? ProjectAction.READ : ProjectAction.MANAGE_MEMBERS);
		ProjectMember member = member(projectId, memberId);
		if (member.role() == ProjectRole.OWNER) {
			requireAnotherOwner(projectId, leaving ? "Hand the project to another owner before leaving it"
					: "A project cannot be left without an owner");
		}
		members.delete(member);
		keepOwnerPointer(granted.project(), clock.instant());
		events.publishEvent(new ProjectAccessRevokedEvent(projectId, memberId));
	}

	private ProjectMember member(UUID projectId, UUID memberId) {
		return members.findByIdProjectIdAndIdUserId(projectId, memberId)
				.orElseThrow(() -> new NotFoundException("member"));
	}

	private void requireAnotherOwner(UUID projectId, String message) {
		if (members.countByIdProjectIdAndRole(projectId, ProjectRole.OWNER) <= 1) {
			throw new InvalidRequestException(message);
		}
	}

	/**
	 * `owner_id` is only a pointer for display and support; permissions are read from the membership table. When the
	 * account it points at stops being an owner, it moves to the member who has been an owner the longest.
	 */
	private void keepOwnerPointer(Project project, Instant now) {
		boolean stillOwner = members.findByIdProjectIdAndIdUserId(project.id(), project.ownerId())
				.filter(member -> member.role() == ProjectRole.OWNER)
				.isPresent();
		if (stillOwner) {
			return;
		}
		members.findByIdProjectIdOrderByCreatedAtAsc(project.id())
				.stream()
				.filter(member -> member.role() == ProjectRole.OWNER)
				.min(Comparator.comparing(ProjectMember::createdAt))
				.ifPresent(owner -> project.changeOwner(owner.userId(), now));
	}

	private static MemberProject summary(Project project, ProjectRole role) {
		return new MemberProject(project.id(), project.name(), project.ownerId(), project.visibility(),
				project.createdAt(), project.updatedAt(), role);
	}

	/** One project with the role of the caller and everybody who can open it. */
	public record ProjectDetail(Project project, ProjectRole role, List<ProjectMember> members) {
	}
}
