package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.CreateProjectRequest;
import com.umlcollab.project.api.dto.ProjectDtos.ProjectDetailResponse;
import com.umlcollab.project.api.dto.ProjectDtos.ProjectResponse;
import com.umlcollab.project.api.dto.ProjectDtos.RenameProjectRequest;
import com.umlcollab.project.application.ProjectService;
import com.umlcollab.project.application.ProjectService.ProjectDetail;
import com.umlcollab.project.domain.AccountDirectory;
import com.umlcollab.project.domain.ProjectMember;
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
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/projects")
@Tag(name = "projects", description = "Projects of the signed-in account")
class ProjectController {

	private final ProjectService projects;
	private final AccountDirectory accounts;

	ProjectController(ProjectService projects, AccountDirectory accounts) {
		this.projects = projects;
		this.accounts = accounts;
	}

	@Operation(summary = "List the projects I own and the ones shared with me, most recently changed first")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Projects with my role on each"),
			@ApiResponse(responseCode = "401", description = "Missing or invalid token") })
	@GetMapping
	List<ProjectResponse> list(@AuthenticationPrincipal Jwt token) {
		return projects.listForUser(CurrentUser.id(token)).stream().map(ProjectResponse::of).toList();
	}

	@Operation(summary = "Create a project; the caller becomes its owner")
	@ApiResponses({ @ApiResponse(responseCode = "201", description = "Created"),
			@ApiResponse(responseCode = "400", description = "Invalid name"),
			@ApiResponse(responseCode = "401", description = "Missing or invalid token") })
	@PostMapping
	@ResponseStatus(HttpStatus.CREATED)
	ProjectResponse create(@AuthenticationPrincipal Jwt token, @Valid @RequestBody CreateProjectRequest request) {
		return ProjectResponse.of(projects.create(CurrentUser.id(token), request.name()));
	}

	@Operation(summary = "One project with its members")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Project"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member") })
	@GetMapping("/{projectId}")
	ProjectDetailResponse get(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId) {
		ProjectDetail detail = projects.get(projectId, CurrentUser.id(token));
		// Members name each other by email; the caller is one of them (checked by get).
		return ProjectDetailResponse.of(detail,
				accounts.emails(detail.members().stream().map(ProjectMember::userId).toList()));
	}

	@Operation(summary = "Rename a project (editor or owner)")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Renamed"),
			@ApiResponse(responseCode = "400", description = "Invalid name"),
			@ApiResponse(responseCode = "403", description = "Viewers cannot rename"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member") })
	@PatchMapping("/{projectId}")
	ProjectResponse rename(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@Valid @RequestBody RenameProjectRequest request) {
		return ProjectResponse.of(projects.rename(projectId, CurrentUser.id(token), request.name()));
	}

	@Operation(summary = "Delete a project (owner only)")
	@ApiResponses({ @ApiResponse(responseCode = "204", description = "Deleted"),
			@ApiResponse(responseCode = "403", description = "Only an owner may delete a project"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member") })
	@DeleteMapping("/{projectId}")
	@ResponseStatus(HttpStatus.NO_CONTENT)
	void delete(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId) {
		projects.delete(projectId, CurrentUser.id(token));
	}
}
