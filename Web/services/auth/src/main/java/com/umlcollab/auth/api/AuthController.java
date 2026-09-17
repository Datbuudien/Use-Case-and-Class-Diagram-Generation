package com.umlcollab.auth.api;

import com.umlcollab.auth.api.dto.AuthDtos.AccessTokenResponse;
import com.umlcollab.auth.api.dto.AuthDtos.LoginRequest;
import com.umlcollab.auth.api.dto.AuthDtos.LoginResponse;
import com.umlcollab.auth.api.dto.AuthDtos.RegisterRequest;
import com.umlcollab.auth.api.dto.AuthDtos.UserResponse;
import com.umlcollab.auth.application.AuthService;
import com.umlcollab.auth.domain.AuthExceptions.InvalidRefreshTokenException;
import com.umlcollab.auth.domain.UserAccount;
import com.umlcollab.auth.infra.redis.RefreshTokenService;
import com.umlcollab.auth.infra.redis.RefreshTokenService.IssuedRefreshToken;
import com.umlcollab.auth.infra.redis.RefreshTokenService.RotatedRefreshToken;
import com.umlcollab.auth.infra.security.TokenService;
import com.umlcollab.auth.infra.security.TokenService.IssuedToken;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.responses.ApiResponse;
import io.swagger.v3.oas.annotations.responses.ApiResponses;
import io.swagger.v3.oas.annotations.tags.Tag;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.validation.Valid;
import java.util.UUID;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.CookieValue;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/auth")
@Tag(name = "auth", description = "Accounts and sessions")
class AuthController {

	private final AuthService authService;
	private final TokenService tokenService;
	private final RefreshTokenService refreshTokens;
	private final RefreshCookies cookies;
	private final RequestOrigin requestOrigin;

	AuthController(AuthService authService, TokenService tokenService, RefreshTokenService refreshTokens,
			RefreshCookies cookies, RequestOrigin requestOrigin) {
		this.authService = authService;
		this.tokenService = tokenService;
		this.refreshTokens = refreshTokens;
		this.cookies = cookies;
		this.requestOrigin = requestOrigin;
	}

	@Operation(summary = "Create an account")
	@ApiResponses({ @ApiResponse(responseCode = "201", description = "Account created"),
			@ApiResponse(responseCode = "400", description = "Invalid body"),
			@ApiResponse(responseCode = "409", description = "Email already registered") })
	@PostMapping("/register")
	@ResponseStatus(HttpStatus.CREATED)
	UserResponse register(@Valid @RequestBody RegisterRequest request) {
		return UserResponse.of(authService.register(request.email(), request.password(), request.displayName()));
	}

	@Operation(summary = "Log in and start a session")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Access token and refresh cookie"),
			@ApiResponse(responseCode = "401", description = "Wrong email or password"),
			@ApiResponse(responseCode = "429", description = "Too many failed attempts") })
	@PostMapping("/login")
	ResponseEntity<LoginResponse> login(@Valid @RequestBody LoginRequest request, HttpServletRequest httpRequest) {
		UserAccount user = authService.login(request.email(), request.password(), httpRequest.getRemoteAddr());
		IssuedToken access = tokenService.accessToken(user);
		IssuedRefreshToken refresh = refreshTokens.issue(user.id());
		return ResponseEntity.ok()
				.header(HttpHeaders.SET_COOKIE, cookies.of(refresh).toString())
				.body(new LoginResponse(access.value(), access.expiresInSeconds(), UserResponse.of(user)));
	}

	/** Rotates the refresh token: the cookie that arrives here is dead once the answer is sent. */
	@Operation(summary = "Exchange the refresh cookie for a new access token")
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "New access token and refresh cookie"),
			@ApiResponse(responseCode = "401", description = "Missing, expired or already used refresh token"),
			@ApiResponse(responseCode = "403", description = "Origin not allowed") })
	@PostMapping("/refresh")
	ResponseEntity<AccessTokenResponse> refresh(
			@CookieValue(name = RefreshCookies.NAME, required = false) String refreshToken,
			HttpServletRequest httpRequest) {
		requestOrigin.verify(httpRequest);
		if (refreshToken == null || refreshToken.isBlank()) {
			throw new InvalidRefreshTokenException();
		}
		RotatedRefreshToken rotated = refreshTokens.rotate(refreshToken);
		IssuedToken access = tokenService.accessToken(authService.require(rotated.userId()));
		return ResponseEntity.ok()
				.header(HttpHeaders.SET_COOKIE, cookies.of(rotated.refreshToken()).toString())
				.body(new AccessTokenResponse(access.value(), access.expiresInSeconds()));
	}

	/** Revokes the whole login session. Unknown or missing cookie still clears the browser cookie. */
	@Operation(summary = "End the session of the refresh cookie")
	@ApiResponses({ @ApiResponse(responseCode = "204", description = "Session revoked and cookie cleared"),
			@ApiResponse(responseCode = "403", description = "Origin not allowed") })
	@PostMapping("/logout")
	ResponseEntity<Void> logout(@CookieValue(name = RefreshCookies.NAME, required = false) String refreshToken,
			HttpServletRequest httpRequest) {
		requestOrigin.verify(httpRequest);
		if (refreshToken != null && !refreshToken.isBlank()) {
			refreshTokens.revoke(refreshToken);
		}
		return ResponseEntity.noContent().header(HttpHeaders.SET_COOKIE, cookies.cleared().toString()).build();
	}

	@Operation(summary = "The account of the access token", security = @io.swagger.v3.oas.annotations.security.SecurityRequirement(name = "bearer"))
	@ApiResponses({ @ApiResponse(responseCode = "200", description = "Account"),
			@ApiResponse(responseCode = "401", description = "Missing or invalid access token"),
			@ApiResponse(responseCode = "404", description = "Account no longer exists") })
	@GetMapping("/me")
	UserResponse me(@AuthenticationPrincipal Jwt jwt) {
		return UserResponse.of(authService.require(UUID.fromString(jwt.getSubject())));
	}
}
