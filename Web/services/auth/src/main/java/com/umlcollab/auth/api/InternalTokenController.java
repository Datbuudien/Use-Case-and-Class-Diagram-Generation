package com.umlcollab.auth.api;

import com.umlcollab.auth.api.dto.AuthDtos.CollabTokenRequest;
import com.umlcollab.auth.api.dto.AuthDtos.CollabTokenResponse;
import com.umlcollab.auth.infra.security.TokenService;
import com.umlcollab.auth.infra.security.TokenService.IssuedToken;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * Mints WebSocket tokens for the project service, which has already checked that the user holds that role on that
 * project. Reachable only inside the Docker network, with the shared internal token; the gateway 404s /internal/**.
 */
@RestController
@RequestMapping("/internal/tokens")
@Tag(name = "internal", description = "Service-to-service endpoints (X-Internal-Token)")
class InternalTokenController {

	private final TokenService tokenService;

	InternalTokenController(TokenService tokenService) {
		this.tokenService = tokenService;
	}

	@Operation(summary = "Mint a collaboration token for one user on one project")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Collaboration token"),
			@ApiResponse(responseCode = "400", description = "Invalid body"),
			@ApiResponse(responseCode = "401", description = "Missing or wrong internal token") })
	@PostMapping("/collab")
	CollabTokenResponse collab(@Valid @RequestBody CollabTokenRequest request) {
		IssuedToken token = tokenService.collabToken(request.userId(), request.projectId(), request.role());
		return new CollabTokenResponse(token.value(), token.expiresInSeconds());
	}
}
