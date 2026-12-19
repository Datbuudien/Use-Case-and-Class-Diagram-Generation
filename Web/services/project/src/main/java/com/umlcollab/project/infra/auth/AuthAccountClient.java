package com.umlcollab.project.infra.auth;

import com.umlcollab.project.config.AppProperties;
import com.umlcollab.project.domain.AccountDirectory;
import java.util.Collection;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.core.ParameterizedTypeReference;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;

/**
 * Asks the auth service's internal account directory ({@code POST /internal/users/lookup}) for the emails of a
 * project's members. Only reachable inside the container network, with the shared internal token.
 */
@Component
class AuthAccountClient implements AccountDirectory {

	private static final Logger log = LoggerFactory.getLogger(AuthAccountClient.class);
	private static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";
	private static final ParameterizedTypeReference<List<Account>> ACCOUNTS = new ParameterizedTypeReference<>() {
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
			List<Account> accounts = client.post()
				.uri("/internal/users/lookup")
				.header(INTERNAL_TOKEN_HEADER, internalToken)
				.contentType(MediaType.APPLICATION_JSON)
				.body(new LookupRequest(List.copyOf(ids)))
				.retrieve()
				.body(ACCOUNTS);
			return accounts == null ? Map.of()
					: accounts.stream()
						.filter(account -> account.id() != null && account.email() != null)
						.collect(Collectors.toMap(Account::id, Account::email, (first, second) -> first));
		}
		catch (RestClientException e) {
			log.warn("The auth service did not name {} members; listing them without emails", ids.size(), e);
			return Map.of();
		}
	}

	private record LookupRequest(List<UUID> ids) {
	}

	private record Account(UUID id, String email) {
	}
}
