package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.ProjectAccessResponse;
import com.umlcollab.project.application.ProjectAccessService;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.util.UUID;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.RestController;

/**
 * Lets the AI and collaboration services ask what one account may do with one project. Reachable only inside the
 * Docker network, with the shared internal token; the gateway answers 404 for /internal/**.
 */
@RestController
@RequestMapping("/internal/projects")
@Tag(name = "internal", description = "Service-to-service endpoints (X-Internal-Token)")
class InternalAccessController {

	private final ProjectAccessService access;

	InternalAccessController(ProjectAccessService access) {
		this.access = access;
	}

	@Operation(summary = "The role of one account on one project")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "owner, editor or viewer"),
			@ApiResponse(responseCode = "401", description = "Missing or wrong internal token"),
			@ApiResponse(responseCode = "404", description = "No such project, or that account is not a member") })
	@GetMapping("/{projectId}/access")
	ProjectAccessResponse access(@PathVariable UUID projectId, @RequestParam UUID userId) {
		return access.roleOnLiveProject(projectId, userId)
				.map(role -> new ProjectAccessResponse(role.api()))
				.orElseThrow(() -> new NotFoundException("project"));
	}
}
