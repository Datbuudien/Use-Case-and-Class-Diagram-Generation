package com.umlcollab.project.api.dto;

import com.umlcollab.project.application.ProjectService.ProjectDetail;
import com.umlcollab.project.application.ShareLinkService.CreatedShareLink;
import com.umlcollab.project.application.ShareLinkService.RedeemResult;
import com.umlcollab.project.domain.MemberProject;
import com.umlcollab.project.domain.Project;
import com.umlcollab.project.domain.ProjectMember;
import com.umlcollab.project.domain.ShareLink;
import com.umlcollab.project.infra.auth.AuthTokenClient.CollabToken;
import com.umlcollab.project.infra.collab.CollabClient.RestoreResult;
import com.umlcollab.project.infra.collab.CollabClient.RestoredDiagram;
import com.umlcollab.project.infra.collab.CollabClient.SnapshotDiagram;
import com.umlcollab.project.infra.collab.CollabClient.SnapshotSummary;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import java.util.function.Function;

/**
 * Request and response bodies. Roles travel in lower case (owner, editor, viewer), the same spelling the web app
 * and the collaboration token use; JPA entities never leave the service.
 */
public final class ProjectDtos {

	private ProjectDtos() {
	}

	public record CreateProjectRequest(@NotBlank @Size(max = Project.NAME_MAX_LENGTH) String name) {
	}

	public record RenameProjectRequest(@NotBlank @Size(max = Project.NAME_MAX_LENGTH) String name) {
	}

	/** A project in the list of the caller, with the role that caller has on it. */
	public record ProjectResponse(
			UUID id,
			String name,
			UUID ownerId,
			String visibility,
			String role,
			Instant createdAt,
			Instant updatedAt) {

		public static ProjectResponse of(MemberProject project) {
			return new ProjectResponse(project.id(), project.name(), project.ownerId(), project.visibility().api(),
					project.role().api(), project.createdAt(), project.updatedAt());
		}
	}

	public record MemberResponse(UUID userId, String role, Instant joinedAt) {

		public static MemberResponse of(ProjectMember member) {
			return new MemberResponse(member.userId(), member.role().api(), member.createdAt());
		}
	}

	public record ProjectDetailResponse(
			UUID id,
			String name,
			UUID ownerId,
			String visibility,
			String role,
			List<MemberResponse> members,
			Instant createdAt,
			Instant updatedAt) {

		public static ProjectDetailResponse of(ProjectDetail detail) {
			Project project = detail.project();
			return new ProjectDetailResponse(project.id(), project.name(), project.ownerId(),
					project.visibility().api(), detail.role().api(),
					detail.members().stream().map(MemberResponse::of).toList(), project.createdAt(),
					project.updatedAt());
		}
	}

	public record ChangeMemberRoleRequest(@NotBlank @Pattern(regexp = "owner|editor|viewer") String role) {
	}

	/** `expiresInDays` may be left out; the service applies its default and its maximum. */
	public record CreateShareLinkRequest(@NotBlank @Pattern(regexp = "editor|viewer") String role,
			Integer expiresInDays) {
	}

	/** The only response that ever carries the raw token. */
	public record CreatedShareLinkResponse(UUID id, String token, String role, Instant expiresAt) {

		public static CreatedShareLinkResponse of(CreatedShareLink created) {
			ShareLink link = created.link();
			return new CreatedShareLinkResponse(link.id(), created.token(), link.role().api(), link.expiresAt());
		}
	}

	public record ShareLinkResponse(
			UUID id,
			String role,
			Instant expiresAt,
			Instant revokedAt,
			boolean active,
			Instant createdAt) {

		public static ShareLinkResponse of(ShareLink link, Instant now) {
			return new ShareLinkResponse(link.id(), link.role().api(), link.expiresAt(), link.revokedAt(),
					link.isActive(now), link.createdAt());
		}
	}

	public record RedeemShareLinkResponse(UUID projectId, String projectName, String role) {

		public static RedeemShareLinkResponse of(RedeemResult result) {
			return new RedeemShareLinkResponse(result.projectId(), result.projectName(), result.role().api());
		}
	}

	public record CollabTokenResponse(String token, String role, long expiresIn) {

		public static CollabTokenResponse of(CollabToken token) {
			return new CollabTokenResponse(token.token(), token.role().api(), token.expiresIn().toSeconds());
		}
	}

	/** Answer of the internal access endpoint, read by the AI and collaboration services. */
	public record ProjectAccessResponse(String role) {
	}

	/**
	 * A snapshot the project can be rolled back to. It is kept by the collaboration service next to the document it
	 * belongs to; this service passes it on rather than keeping a second copy that could fall behind.
	 */
	public record SnapshotResponse(
			UUID id,
			String reason,
			UUID createdBy,
			Instant createdAt,
			UUID jobId,
			List<SnapshotDiagramResponse> diagrams) {

		public static SnapshotResponse of(SnapshotSummary snapshot) {
			return new SnapshotResponse(snapshot.id(), snapshot.reason(), snapshot.createdBy(), snapshot.createdAt(),
					snapshot.jobId(), mapDiagrams(snapshot.diagrams(), SnapshotDiagramResponse::of));
		}
	}

	/** The diagrams as they were when the snapshot was taken: enough to tell two snapshots apart. */
	public record SnapshotDiagramResponse(String id, String type, String name) {

		public static SnapshotDiagramResponse of(SnapshotDiagram diagram) {
			return new SnapshotDiagramResponse(diagram.id(), diagram.type(), diagram.name());
		}
	}

	/** `snapshotId` is the snapshot taken of the state that was replaced, so a restore can itself be undone. */
	public record RestoreSnapshotResponse(UUID snapshotId, UUID restoredFrom, List<RestoredDiagramResponse> diagrams) {

		public static RestoreSnapshotResponse of(RestoreResult result) {
			return new RestoreSnapshotResponse(result.snapshotId(), result.restoredFrom(),
					mapDiagrams(result.diagrams(), RestoredDiagramResponse::of));
		}
	}

	public record RestoredDiagramResponse(String diagramId, String type, String name) {

		public static RestoredDiagramResponse of(RestoredDiagram diagram) {
			return new RestoredDiagramResponse(diagram.diagramId(), diagram.type(), diagram.name());
		}
	}

	/** Another service may leave a list out of its answer; an answer of this API always has one. */
	private static <S, T> List<T> mapDiagrams(List<S> source, Function<S, T> mapper) {
		return source == null ? List.of() : source.stream().map(mapper).toList();
	}
}
