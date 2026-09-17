package com.umlcollab.project.api;

import java.util.UUID;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.security.oauth2.server.resource.InvalidBearerTokenException;

/** The caller, read from the verified token. Headers added by the gateway are never used for this. */
final class CurrentUser {

	private CurrentUser() {
	}

	static UUID id(Jwt token) {
		String subject = token.getSubject();
		try {
			return UUID.fromString(subject);
		}
		catch (IllegalArgumentException | NullPointerException e) {
			throw new InvalidBearerTokenException("The token has no account id in its subject");
		}
	}
}
