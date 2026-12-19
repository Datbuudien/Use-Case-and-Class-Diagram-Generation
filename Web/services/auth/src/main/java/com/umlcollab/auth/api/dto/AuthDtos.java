package com.umlcollab.auth.api.dto;

import com.umlcollab.auth.application.AccountDirectory;
import com.umlcollab.auth.domain.UserAccount;
import jakarta.validation.constraints.Email;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;
import java.util.List;
import java.util.UUID;

/** Request and response bodies of the public and internal API. */
public final class AuthDtos {

	private AuthDtos() {
	}

	public record RegisterRequest(
			@Email @NotBlank @Size(max = 320) String email,
			@NotBlank @Size(min = 8, max = 128) String password,
			@NotBlank @Size(max = 80) String displayName) {
	}

	public record LoginRequest(@NotBlank @Size(max = 320) String email, @NotBlank @Size(max = 128) String password) {
	}

	public record UserResponse(UUID id, String email, String displayName, List<String> roles) {

		public static UserResponse of(UserAccount user) {
			return new UserResponse(user.id(), user.email(), user.displayName(), List.of(user.role().name()));
		}
	}

	/** The refresh token is not in the body: it travels in an httpOnly cookie. */
	public record LoginResponse(String accessToken, long expiresIn, UserResponse user) {
	}

	public record AccessTokenResponse(String accessToken, long expiresIn) {
	}

	public record CollabTokenRequest(
			@NotNull UUID userId,
			@NotNull UUID projectId,
			@NotBlank @Pattern(regexp = "owner|editor|viewer") String role) {
	}

	public record CollabTokenResponse(String token, long expiresIn) {
	}

	/** Who an account is, for showing it to people: never the password hash or the role. */
	public record AccountSummary(UUID id, String email, String displayName) {

		public static AccountSummary of(UserAccount user) {
			return new AccountSummary(user.id(), user.email(), user.displayName());
		}
	}

	public record EmailLookupRequest(@NotBlank @Size(max = 320) String email) {
	}

	public record AccountLookupRequest(@NotNull @Size(max = AccountDirectory.MAX_LOOKUP) List<@NotNull UUID> ids) {
	}
}
