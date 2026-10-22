package com.umlcollab.stats.infra.project;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.ProjectMembership;
import com.umlcollab.stats.domain.StatsExceptions.DependencyUnavailableException;
import java.util.UUID;
import org.springframework.http.HttpStatus;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

/**
 * Asks the project service's internal access check ({@code GET /internal/projects/{id}/access?userId=}), as the AI
 * service does: 200 with a role for a member of a live project, 404 for anybody else. Only reachable inside the
 * container network, with the shared internal token.
 */
@Component
class ProjectAccessClient implements ProjectMembership {

	private static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";

	private final RestClient client;
	private final String internalToken;

	ProjectAccessClient(RestClient.Builder builder, AppProperties properties) {
		SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
		requestFactory.setConnectTimeout(properties.project().timeout());
		requestFactory.setReadTimeout(properties.project().timeout());
		this.client = builder.baseUrl(properties.project().baseUrl()).requestFactory(requestFactory).build();
		this.internalToken = properties.internalToken();
	}

	@Override
	public boolean isMember(UUID projectId, UUID userId) {
		try {
			AccessAnswer answer = client.get()
				.uri("/internal/projects/{projectId}/access?userId={userId}", projectId, userId)
				.header(INTERNAL_TOKEN_HEADER, internalToken)
				.retrieve()
				.body(AccessAnswer.class);
			if (answer == null || answer.role() == null || answer.role().isBlank()) {
				throw new DependencyUnavailableException("project service",
						new IllegalStateException("access answer without a role"));
			}
			return true;
		}
		catch (RestClientResponseException e) {
			if (e.getStatusCode().isSameCodeAs(HttpStatus.NOT_FOUND)) {
				return false;
			}
			throw new DependencyUnavailableException("project service", e);
		}
		catch (RestClientException e) {
			throw new DependencyUnavailableException("project service", e);
		}
	}

	private record AccessAnswer(String role) {
	}
}
