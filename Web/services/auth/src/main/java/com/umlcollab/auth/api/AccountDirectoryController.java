package com.umlcollab.auth.api;

import com.umlcollab.auth.api.dto.AuthDtos.AccountLookupRequest;
import com.umlcollab.auth.api.dto.AuthDtos.AccountSummary;
import com.umlcollab.auth.api.dto.AuthDtos.EmailLookupRequest;
import com.umlcollab.auth.application.AccountDirectory;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.validation.Valid;
import java.util.List;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * Who an account is, for the other services: the project service names the members of a project, the stats service
 * the users of its admin pages and the account an administrator types the email of. People never see an account id.
 * Reachable only inside the Docker network, with the shared internal token; the gateway 404s /internal/**.
 */
@RestController
@RequestMapping("/internal/users")
@Tag(name = "internal", description = "Service-to-service endpoints (X-Internal-Token)")
class AccountDirectoryController {

	private final AccountDirectory directory;

	AccountDirectoryController(AccountDirectory directory) {
		this.directory = directory;
	}

	@Operation(summary = "Every account, by email",
			description = "For the admin page that lists all users; cut at AccountDirectory.MAX_DIRECTORY accounts.")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The accounts, sorted by email"),
			@ApiResponse(responseCode = "401", description = "Missing or wrong internal token") })
	@GetMapping
	List<AccountSummary> everyone() {
		return directory.everyone().stream().map(AccountSummary::of).toList();
	}

	@Operation(summary = "Name accounts by their ids")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "The accounts that exist, in no set order"),
			@ApiResponse(responseCode = "400", description = "No list of ids, or too many"),
			@ApiResponse(responseCode = "401", description = "Missing or wrong internal token") })
	@PostMapping("/lookup")
	List<AccountSummary> lookup(@Valid @RequestBody AccountLookupRequest request) {
		return directory.byIds(request.ids()).stream().map(AccountSummary::of).toList();
	}

	@Operation(summary = "The account of an email")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Account"),
			@ApiResponse(responseCode = "401", description = "Missing or wrong internal token"),
			@ApiResponse(responseCode = "404", description = "No account has this email") })
	// POST with a body: an email may hold a `+`, which a query string would turn into a space.
	@PostMapping("/by-email")
	AccountSummary byEmail(@Valid @RequestBody EmailLookupRequest request) {
		return AccountSummary.of(directory.byEmail(request.email()));
	}
}
