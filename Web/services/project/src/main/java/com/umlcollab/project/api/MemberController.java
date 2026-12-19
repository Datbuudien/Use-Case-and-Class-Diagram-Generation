package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.ChangeMemberRoleRequest;
import com.umlcollab.project.api.dto.ProjectDtos.MemberResponse;
import com.umlcollab.project.application.ProjectService;
import com.umlcollab.project.domain.AccountDirectory;
import com.umlcollab.project.domain.ProjectMember;
import com.umlcollab.project.domain.ProjectRole;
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
import org.springframework.web.bind.annotation.PatchMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/projects/{projectId}/members")
@Tag(name = "members", description = "Who may open a project")
class MemberController {

	private final ProjectService projects;
	private final AccountDirectory accounts;

	MemberController(ProjectService projects, AccountDirectory accounts) {
		this.projects = projects;
		this.accounts = accounts;
	}

	@Operation(summary = "Change the role of a member (owner only)")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "New role"),
			@ApiResponse(responseCode = "400", description = "The project would be left without an owner"),
			@ApiResponse(responseCode = "403", description = "Only an owner may manage members"),
			@ApiResponse(responseCode = "404", description = "No such project or member") })
	@PatchMapping("/{userId}")
	MemberResponse changeRole(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@PathVariable UUID userId, @Valid @RequestBody ChangeMemberRoleRequest request) {
		ProjectMember member = projects.changeMemberRole(projectId, CurrentUser.id(token), userId,
				ProjectRole.fromApi(request.role()));
		return MemberResponse.of(member, accounts.emails(List.of(member.userId())));
	}

	@Operation(summary = "Remove a member (owner), or leave the project (anyone but its owner)")
	@ApiResponses({ @ApiResponse(responseCode = "204", description = "Removed"),
			@ApiResponse(responseCode = "400", description = "An owner has to hand the project on before leaving"),
			@ApiResponse(responseCode = "403", description = "Only an owner may remove somebody else"),
			@ApiResponse(responseCode = "404", description = "No such project or member") })
	@DeleteMapping("/{userId}")
	@ResponseStatus(HttpStatus.NO_CONTENT)
	void remove(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId, @PathVariable UUID userId) {
		projects.removeMember(projectId, CurrentUser.id(token), userId);
	}
}
