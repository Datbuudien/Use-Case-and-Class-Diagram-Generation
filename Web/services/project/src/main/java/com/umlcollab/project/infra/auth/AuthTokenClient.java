package com.umlcollab.project.infra.auth;

import com.umlcollab.project.config.AppProperties;
import com.umlcollab.project.domain.ProjectRole;
import java.time.Duration;
import java.util.UUID;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

/**
 * Asks the auth service for a collaboration token. Auth is the only signer of the platform, so this service never
 * holds the private key; it only vouches that the user really has that role on that project.
 */
@Component
public class AuthTokenClient {

	private static final Logger log = LoggerFactory.getLogger(AuthTokenClient.class);
	private static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";

	private final RestClient client;
	private final String internalToken;

	AuthTokenClient(RestClient.Builder builder, AppProperties properties) {
		SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
		// A user waiting to open a diagram should get an error quickly rather than a hanging request.
		requestFactory.setConnectTimeout(properties.auth().timeout());
		requestFactory.setReadTimeout(properties.auth().timeout());
		this.client = builder.baseUrl(properties.auth().baseUrl()).requestFactory(requestFactory).build();
		this.internalToken = properties.internalToken();
	}

	public CollabToken mintCollabToken(UUID userId, UUID projectId, ProjectRole role) {
		CollabTokenResponse response;
		try {
			response = client.post()
					.uri("/internal/tokens/collab")
					.header(INTERNAL_TOKEN_HEADER, internalToken)
					.contentType(MediaType.APPLICATION_JSON)
					.body(new CollabTokenRequest(userId, projectId, role.api()))
					.retrieve()
					.body(CollabTokenResponse.class);
		}
		catch (RestClientException e) {
			// Never the token itself, and never the internal secret.
			log.warn("Auth refused or did not answer a collaboration token for project {}", projectId, e);
			throw new AuthUnavailableException("The token service is unavailable", e);
		}
		if (response == null || response.token() == null || response.token().isBlank()) {
			throw new AuthUnavailableException("The token service returned no token");
		}
		return new CollabToken(response.token(), Duration.ofSeconds(response.expiresIn()), role);
	}

	record CollabTokenRequest(UUID userId, UUID projectId, String role) {
	}

	record CollabTokenResponse(String token, long expiresIn) {
	}

	public record CollabToken(String token, Duration expiresIn, ProjectRole role) {
	}
}
