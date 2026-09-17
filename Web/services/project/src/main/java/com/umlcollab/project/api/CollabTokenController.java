package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.CollabTokenResponse;
import com.umlcollab.project.application.CollabTokenService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.util.UUID;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/projects/{projectId}/collab-token")
@Tag(name = "projects", description = "Projects of the signed-in account")
class CollabTokenController {

	private final CollabTokenService collabTokens;

	CollabTokenController(CollabTokenService collabTokens) {
		this.collabTokens = collabTokens;
	}

	@Operation(summary = "Get the short-lived token that opens the collaboration WebSocket of this project")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Token, role and lifetime in seconds"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member"),
			@ApiResponse(responseCode = "503", description = "The token service is unavailable") })
	@PostMapping
	CollabTokenResponse issue(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId) {
		return CollabTokenResponse.of(collabTokens.issue(projectId, CurrentUser.id(token)));
	}
}
