package com.umlcollab.project.api;

import com.umlcollab.project.api.dto.ProjectDtos.RedeemShareLinkResponse;
import com.umlcollab.project.application.ShareLinkService;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/share")
@Tag(name = "share-links", description = "Invitation links for a project")
class ShareRedeemController {

	private final ShareLinkService shareLinks;

	ShareRedeemController(ShareLinkService shareLinks) {
		this.shareLinks = shareLinks;
	}

	@Operation(summary = "Accept an invitation. An existing member keeps their role if it is already the higher one")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The project and the resulting role"),
			@ApiResponse(responseCode = "401", description = "Missing or invalid token"),
			@ApiResponse(responseCode = "404", description = "Unknown, expired or revoked link") })
	@PostMapping("/{token}/redeem")
	RedeemShareLinkResponse redeem(@AuthenticationPrincipal Jwt jwt, @PathVariable String token) {
		return RedeemShareLinkResponse.of(shareLinks.redeem(token, CurrentUser.id(jwt)));
	}
}
