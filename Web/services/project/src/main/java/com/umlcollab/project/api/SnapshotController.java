package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.RestoreSnapshotResponse;
import com.umlcollab.project.api.dto.ProjectDtos.SnapshotResponse;
import com.umlcollab.project.application.SnapshotService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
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

	@Operation(summary = "List the snapshots of a project, newest first")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Snapshots, newest first"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@GetMapping
	List<SnapshotResponse> list(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId) {
		return snapshots.list(projectId, CurrentUser.id(token)).stream().map(SnapshotResponse::of).toList();
	}

	@Operation(summary = "Save the document as it is now (editor)")
	@ApiResponses({ @ApiResponse(responseCode = "201", description = "The snapshot that was taken"),
			@ApiResponse(responseCode = "403", description = "A viewer may not write a snapshot"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@PostMapping
	@ResponseStatus(HttpStatus.CREATED)
	SnapshotResponse create(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId) {
		return SnapshotResponse.of(snapshots.create(projectId, CurrentUser.id(token)));
	}

	@Operation(summary = "Put the document back as it was at a snapshot (editor)")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "What was restored, and the snapshot of the "
			+ "state that was replaced"),
			@ApiResponse(responseCode = "403", description = "A viewer may not restore"),
			@ApiResponse(responseCode = "404", description = "No such project or snapshot"),
			@ApiResponse(responseCode = "503", description = "The collaboration service is unavailable") })
	@PostMapping("/{snapshotId}/restore")
	RestoreSnapshotResponse restore(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@PathVariable UUID snapshotId) {
		return RestoreSnapshotResponse.of(snapshots.restore(projectId, snapshotId, CurrentUser.id(token)));
	}
}
