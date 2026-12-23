package com.umlcollab.project.application;

import com.umlcollab.project.application.ProjectAccessService.ProjectAccess;
import com.umlcollab.project.config.AppProperties;
import com.umlcollab.project.domain.Project;
import com.umlcollab.project.domain.ProjectAction;
import com.umlcollab.project.domain.ProjectExceptions.InvalidRequestException;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import com.umlcollab.project.domain.ProjectMember;
import com.umlcollab.project.domain.ProjectMemberRepository;
import com.umlcollab.project.domain.ProjectRepository;
import com.umlcollab.project.domain.ProjectRole;
import com.umlcollab.project.domain.ShareLink;
import com.umlcollab.project.domain.ShareLinkRepository;
import com.umlcollab.project.domain.Visibility;
import com.umlcollab.project.infra.security.ShareTokens;
import java.time.Clock;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.context.ApplicationEventPublisher;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

/** Invitation links: an owner creates one, anyone holding it becomes a member with the role written on the link. */
@Service
public class ShareLinkService {

	private final ShareLinkRepository links;
	private final ProjectRepository projects;
	private final ProjectMemberRepository members;
	private final ProjectAccessService access;
	private final AppProperties properties;
	private final Clock clock;
	private final ApplicationEventPublisher events;

	ShareLinkService(ShareLinkRepository links, ProjectRepository projects, ProjectMemberRepository members,
			ProjectAccessService access, AppProperties properties, Clock clock, ApplicationEventPublisher events) {
		this.events = events;
		this.links = links;
		this.projects = projects;
		this.members = members;
		this.access = access;
		this.properties = properties;
		this.clock = clock;
	}

	@Transactional
	public CreatedShareLink create(UUID projectId, UUID actorId, ProjectRole role, Integer expiresInDays) {
		ProjectAccess granted = access.require(projectId, actorId, ProjectAction.MANAGE_SHARE_LINKS);
		if (role == ProjectRole.OWNER) {
			throw new InvalidRequestException("A share link cannot hand out ownership");
		}
		Instant now = clock.instant();
		String token = ShareTokens.newToken();
		ShareLink link = links.save(new ShareLink(projectId, ShareTokens.hash(token), role,
				now.plus(Duration.ofDays(validDays(expiresInDays))), actorId, now));
		granted.project().setVisibility(Visibility.LINK, now);
		// The only moment the raw token exists: it is not stored and cannot be shown again.
		return new CreatedShareLink(link, token);
	}

	@Transactional(readOnly = true)
	public List<ShareLink> list(UUID projectId, UUID actorId) {
		access.require(projectId, actorId, ProjectAction.MANAGE_SHARE_LINKS);
		return links.findByProjectIdOrderByCreatedAtDesc(projectId);
	}

	@Transactional
	public void revoke(UUID projectId, UUID actorId, UUID linkId) {
		ProjectAccess granted = access.require(projectId, actorId, ProjectAction.MANAGE_SHARE_LINKS);
		ShareLink link = links.findByIdAndProjectId(linkId, projectId)
				.orElseThrow(() -> new NotFoundException("share link"));
		Instant now = clock.instant();
		link.revoke(now);
		if (links.countByProjectIdAndRevokedAtIsNullAndExpiresAtAfter(projectId, now) == 0) {
			granted.project().setVisibility(Visibility.PRIVATE, now);
		}
	}

	/**
	 * A wrong, expired or revoked token all answer the same 404, so the endpoint cannot be used to find out whether
	 * a link ever existed. Redeeming never lowers a role: an editor opening a viewer link stays an editor.
	 */
	@Transactional
	public RedeemResult redeem(String token, UUID userId) {
		Instant now = clock.instant();
		ShareLink link = links.findByTokenHash(ShareTokens.hash(token))
				.filter(candidate -> candidate.isActive(now))
				.orElseThrow(() -> new NotFoundException("share link"));
		Project project = projects.findByIdAndDeletedAtIsNull(link.projectId())
				.orElseThrow(() -> new NotFoundException("share link"));
		ProjectRole granted = access.roleOf(project.id(), userId)
				.map(current -> ProjectRole.strongest(current, link.role()))
				.orElse(link.role());
		members.findByIdProjectIdAndIdUserId(project.id(), userId)
				.ifPresentOrElse(member -> {
					if (member.role() != granted) {
						member.changeRole(granted, now);
						events.publishEvent(new ProjectAccessChangedEvent(project.id(), userId));
					}
				},
						() -> members.save(new ProjectMember(project.id(), userId, granted, now)));
		return new RedeemResult(project.id(), project.name(), granted);
	}

	private int validDays(Integer requested) {
		int days = requested == null ? properties.shareLink().defaultDays() : requested;
		if (days < 1 || days > properties.shareLink().maxDays()) {
			throw new InvalidRequestException(
					"A share link lives between 1 and %d days".formatted(properties.shareLink().maxDays()));
		}
		return days;
	}

	public record CreatedShareLink(ShareLink link, String token) {
	}

	public record RedeemResult(UUID projectId, String projectName, ProjectRole role) {
	}
}
