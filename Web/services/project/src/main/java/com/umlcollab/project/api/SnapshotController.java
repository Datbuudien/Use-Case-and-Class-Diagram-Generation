package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.OverwriteSnapshotRequest;
import com.umlcollab.project.api.dto.ProjectDtos.RestoreSnapshotRequest;
import com.umlcollab.project.api.dto.ProjectDtos.RestoreSnapshotResponse;
import com.umlcollab.project.api.dto.ProjectDtos.SnapshotDetailResponse;
import com.umlcollab.project.api.dto.ProjectDtos.SnapshotResponse;
import com.umlcollab.project.api.dto.ProjectDtos.SnapshotTextRequest;
import com.umlcollab.project.application.SnapshotService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * Rolling a project back (F12). The snapshots themselves belong to the collaboration service, which owns the
 * document; these endpoints decide who may ask for them and pass the question on.
 */
@RestController
@RequestMapping("/projects/{projectId}/snapshots")
@Tag(name = "snapshots", description = "Saved states of the document of a project")
class SnapshotController {

	private final SnapshotService snapshots;

	SnapshotController(SnapshotService snapshots) {
		this.snapshots = snapshots;
	}

	@Operation(summary = "List the snapshots of a project, newest first",
			description = "Each snapshot names its parent (the one the document stood on when it was taken), so the "
					+ "list is a tree; `head` marks the snapshot the document stands on now.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Snapshots, newest first"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@GetMapping
	List<SnapshotResponse> list(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId) {
		return snapshots.list(projectId, CurrentUser.id(token)).stream().map(SnapshotResponse::of).toList();
	}

	@Operation(summary = "Read one snapshot with the IR of its diagrams, for a preview")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The snapshot and its IR"),
			@ApiResponse(responseCode = "404", description = "No such project or snapshot"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@GetMapping("/{snapshotId}")
	SnapshotDetailResponse get(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@PathVariable UUID snapshotId) {
		return SnapshotDetailResponse.of(snapshots.get(projectId, snapshotId, CurrentUser.id(token)));
	}

	@Operation(summary = "Save the document as it is now under a name (editor)")
	@ApiResponses({ @ApiResponse(responseCode = "201", description = "The snapshot that was taken"),
			@ApiResponse(responseCode = "400", description = "No name, or a name or note that is too long"),
			@ApiResponse(responseCode = "403", description = "A viewer may not write a snapshot"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@PostMapping
	@ResponseStatus(HttpStatus.CREATED)
	SnapshotResponse create(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@Valid @RequestBody SnapshotTextRequest request) {
		return SnapshotResponse.of(snapshots.create(projectId, CurrentUser.id(token), request.text()));
	}

	@Operation(summary = "Overwrite the newest manual snapshot with the document as it is now (editor)",
			description = "Keeps the id and the place in the tree and moves `updatedAt`. Snapshots taken before an AI "
					+ "turn or a restore are never overwritten, and neither is an older manual one.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The overwritten snapshot"),
			@ApiResponse(responseCode = "403", description = "A viewer may not overwrite a snapshot"),
			@ApiResponse(responseCode = "404", description = "No such project or snapshot"),
			@ApiResponse(responseCode = "409", description = "snapshot-not-overwritable: an automatic snapshot; "
					+ "snapshot-not-latest: a newer manual snapshot exists"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@PostMapping("/{snapshotId}/overwrite")
	SnapshotResponse overwrite(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@PathVariable UUID snapshotId, @Valid @RequestBody OverwriteSnapshotRequest request) {
		return SnapshotResponse.of(snapshots.overwrite(projectId, snapshotId, CurrentUser.id(token), request.text()));
	}

	@Operation(summary = "Rename a snapshot or change its note, automatic ones included (editor)")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The renamed snapshot"),
			@ApiResponse(responseCode = "400", description = "No name, or a name or note that is too long"),
			@ApiResponse(responseCode = "403", description = "A viewer may not rename a snapshot"),
			@ApiResponse(responseCode = "404", description = "No such project or snapshot"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@PatchMapping("/{snapshotId}")
	SnapshotResponse rename(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@PathVariable UUID snapshotId, @Valid @RequestBody SnapshotTextRequest request) {
		return SnapshotResponse.of(snapshots.rename(projectId, snapshotId, CurrentUser.id(token), request.text()));
	}

	@Operation(summary = "Put the document back as it was at a snapshot (editor)",
			description = "`save` is the name to keep the current state under first, or null to keep nothing — in "
					+ "which case the current state cannot be recovered. The body is required.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "What was restored, and the snapshot of the "
			+ "replaced state if one was kept"),
			@ApiResponse(responseCode = "400", description = "No body, or a name or note that is too long"),
			@ApiResponse(responseCode = "403", description = "A viewer may not restore"),
			@ApiResponse(responseCode = "404", description = "No such project or snapshot"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@PostMapping("/{snapshotId}/restore")
	RestoreSnapshotResponse restore(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@PathVariable UUID snapshotId, @Valid @RequestBody RestoreSnapshotRequest request) {
		return RestoreSnapshotResponse
			.of(snapshots.restore(projectId, snapshotId, CurrentUser.id(token), request.saveText()));
	}
}
