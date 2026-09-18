package com.umlcollab.gateway.config;

import java.util.List;
import org.springframework.boot.context.properties.ConfigurationProperties;

/**
 * Settings of the gateway itself. Routes live in `spring.cloud.gateway.server.webflux.routes` because they are read
 * by the framework.
 *
 * @param jwt what a token must say before a request is let in
 * @param corsAllowedOrigins the browser origins allowed to call the API
 */
@ConfigurationProperties(prefix = "app")
public record AppProperties(Jwt jwt, List<String> corsAllowedOrigins) {

	/**
	 * @param issuer the auth service; a token signed by anybody else is refused
	 * @param audience tokens minted for the API. Collaboration tokens carry `uml-collab` and must not open the API
	 */
	public record Jwt(String issuer, String audience) {
	}
}
