package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.CreateShareLinkRequest;
import com.umlcollab.project.api.dto.ProjectDtos.CreatedShareLinkResponse;
import com.umlcollab.project.api.dto.ProjectDtos.ShareLinkResponse;
import com.umlcollab.project.application.ShareLinkService;
import com.umlcollab.project.domain.ProjectRole;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import java.time.Clock;
import java.time.Instant;
import java.util.List;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/projects/{projectId}/share-links")
@Tag(name = "share-links", description = "Invitation links for a project")
class ShareLinkController {

	private final ShareLinkService shareLinks;
	private final Clock clock;

	ShareLinkController(ShareLinkService shareLinks, Clock clock) {
		this.shareLinks = shareLinks;
		this.clock = clock;
	}

	@Operation(summary = "List the share links of a project (owner only); the tokens themselves are not stored")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Links without their tokens"),
			@ApiResponse(responseCode = "403", description = "Only an owner may see share links"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member") })
	@GetMapping
	List<ShareLinkResponse> list(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId) {
		Instant now = clock.instant();
		return shareLinks.list(projectId, CurrentUser.id(token))
				.stream()
				.map(link -> ShareLinkResponse.of(link, now))
				.toList();
	}

	@Operation(summary = "Create a share link (owner only). The token is in this response and nowhere else")
	@ApiResponses({ @ApiResponse(responseCode = "201", description = "The link, including its raw token"),
			@ApiResponse(responseCode = "400", description = "A link cannot grant ownership, or the lifetime is out "
					+ "of range"),
			@ApiResponse(responseCode = "403", description = "Only an owner may create share links"),
			@ApiResponse(responseCode = "404", description = "No such project, or the caller is not a member") })
	@PostMapping
	@ResponseStatus(HttpStatus.CREATED)
	CreatedShareLinkResponse create(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId,
			@Valid @RequestBody CreateShareLinkRequest request) {
		return CreatedShareLinkResponse.of(shareLinks.create(projectId, CurrentUser.id(token),
				ProjectRole.fromApi(request.role()), request.expiresInDays()));
	}

	@Operation(summary = "Revoke a share link (owner only)")
	@ApiResponses({ @ApiResponse(responseCode = "204", description = "Revoked"),
			@ApiResponse(responseCode = "403", description = "Only an owner may revoke share links"),
			@ApiResponse(responseCode = "404", description = "No such project or link") })
	@DeleteMapping("/{linkId}")
	@ResponseStatus(HttpStatus.NO_CONTENT)
	void revoke(@AuthenticationPrincipal Jwt token, @PathVariable UUID projectId, @PathVariable UUID linkId) {
		shareLinks.revoke(projectId, CurrentUser.id(token), linkId);
	}
}
