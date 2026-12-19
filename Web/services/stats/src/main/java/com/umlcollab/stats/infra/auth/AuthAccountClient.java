package com.umlcollab.stats.infra.auth;

import com.umlcollab.stats.config.AppProperties;
import com.umlcollab.stats.domain.AccountDirectory;
import com.umlcollab.stats.domain.StatsExceptions.DependencyUnavailableException;
import com.umlcollab.stats.domain.StatsExceptions.NotFoundException;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.UUID;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

/**
 * Asks the auth service's internal account directory ({@code POST /internal/users/lookup},
 * {@code POST /internal/users/by-email}). Only reachable inside the container network, with the shared internal token.
 */
@Component
class AuthAccountClient implements AccountDirectory {

	private static final Logger log = LoggerFactory.getLogger(AuthAccountClient.class);
	private static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";
	private static final ParameterizedTypeReference<List<Found>> ACCOUNTS = new ParameterizedTypeReference<>() {
	};

	private final RestClient client;
	private final String internalToken;

	AuthAccountClient(RestClient.Builder builder, AppProperties properties) {
		SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
		requestFactory.setConnectTimeout(properties.auth().timeout());
		requestFactory.setReadTimeout(properties.auth().timeout());
		this.client = builder.baseUrl(properties.auth().baseUrl()).requestFactory(requestFactory).build();
		this.internalToken = properties.internalToken();
	}

	@Override
	public Map<UUID, String> emails(Collection<UUID> ids) {
		if (ids.isEmpty()) {
			return Map.of();
		}
		try {
			List<Found> accounts = client.post()
				.uri("/internal/users/lookup")
				.header(INTERNAL_TOKEN_HEADER, internalToken)
				.contentType(MediaType.APPLICATION_JSON)
				.body(new LookupRequest(List.copyOf(ids)))
				.retrieve()
				.body(ACCOUNTS);
			return accounts == null ? Map.of()
					: accounts.stream()
						.filter(account -> account.id() != null && account.email() != null)
						.collect(Collectors.toMap(Found::id, Found::email, (first, second) -> first));
		}
		catch (RestClientException e) {
			log.warn("The auth service did not name {} accounts; showing the figures without emails", ids.size(), e);
			return Map.of();
		}
	}

	@Override
	public Optional<List<Account>> everyone() {
		try {
			List<Found> found = client.get()
				.uri("/internal/users")
				.header(INTERNAL_TOKEN_HEADER, internalToken)
				.retrieve()
				.body(ACCOUNTS);
			return Optional.of(found == null ? List.of()
					: found.stream()
						.filter(account -> account.id() != null)
						.map(account -> new Account(account.id(), account.email()))
						.toList());
		}
		catch (RestClientException e) {
			log.warn("The auth service did not list the accounts; listing only the users with usage", e);
			return Optional.empty();
		}
	}

	@Override
	public Account byEmail(String email) {
		try {
			Found account = client.post()
				.uri("/internal/users/by-email")
				.header(INTERNAL_TOKEN_HEADER, internalToken)
				.contentType(MediaType.APPLICATION_JSON)
				.body(new EmailRequest(email))
				.retrieve()
				.body(Found.class);
			if (account == null || account.id() == null) {
				throw new DependencyUnavailableException("auth service",
						new IllegalStateException("account answer without an id"));
			}
			return new Account(account.id(), account.email() != null ? account.email() : email);
		}
		catch (RestClientResponseException e) {
			if (e.getStatusCode().isSameCodeAs(HttpStatus.NOT_FOUND)) {
				throw new NotFoundException("account");
			}
			throw new DependencyUnavailableException("auth service", e);
		}
		catch (RestClientException e) {
			throw new DependencyUnavailableException("auth service", e);
		}
	}

	private record LookupRequest(List<UUID> ids) {
	}

	private record EmailRequest(String email) {
	}

	private record Found(UUID id, String email) {
	}
}
