package com.umlcollab.gateway.config;

import com.umlcollab.gateway.error.Problems;
import java.util.List;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.http.HttpStatus;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.web.reactive.EnableWebFluxSecurity;
import org.springframework.security.config.web.server.ServerHttpSecurity;
import org.springframework.security.oauth2.core.DelegatingOAuth2TokenValidator;
import org.springframework.security.oauth2.jwt.JwtClaimNames;
import org.springframework.security.oauth2.jwt.JwtClaimValidator;
import org.springframework.security.oauth2.jwt.JwtValidators;
import org.springframework.security.oauth2.jwt.NimbusReactiveJwtDecoder;
import org.springframework.security.oauth2.jwt.ReactiveJwtDecoder;
import org.springframework.security.oauth2.server.resource.authentication.JwtAuthenticationConverter;
import org.springframework.security.oauth2.server.resource.authentication.JwtGrantedAuthoritiesConverter;
import org.springframework.security.oauth2.server.resource.authentication.ReactiveJwtAuthenticationConverterAdapter;
import org.springframework.security.web.server.SecurityWebFilterChain;
import org.springframework.security.web.server.ServerAuthenticationEntryPoint;
import org.springframework.security.web.server.authorization.ServerAccessDeniedHandler;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.reactive.CorsConfigurationSource;
import org.springframework.web.cors.reactive.UrlBasedCorsConfigurationSource;

/**
 * The edge of the platform. A request that carries no valid token never reaches a service, except on the handful of
 * endpoints that exist precisely to get one.
 *
 * <p>The services behind the gateway verify the token again themselves; this chain is the first of the two locks, not
 * the only one.
 */
@Configuration(proxyBeanMethods = false)
@EnableWebFluxSecurity
class SecurityConfig {

	private static final ServerAuthenticationEntryPoint UNAUTHORIZED = (exchange, denied) -> Problems
			.write(exchange, HttpStatus.UNAUTHORIZED, "unauthorized", "Sign in and try again");

	private static final ServerAccessDeniedHandler FORBIDDEN = (exchange, denied) -> Problems.write(exchange,
			HttpStatus.FORBIDDEN, "forbidden", "This action is not allowed");

	@Bean
	SecurityWebFilterChain securityWebFilterChain(ServerHttpSecurity http) {
		return http
				// The gateway keeps no session and reads no cookie of its own, so there is nothing here for CSRF to
				// protect; the auth service checks the Origin of the cookie endpoints behind it.
				.csrf(ServerHttpSecurity.CsrfSpec::disable)
				.httpBasic(ServerHttpSecurity.HttpBasicSpec::disable)
				.formLogin(ServerHttpSecurity.FormLoginSpec::disable)
				.cors(Customizer.withDefaults())
				.authorizeExchange(exchange -> exchange
						.pathMatchers(HttpMethod.OPTIONS, "/**").permitAll()
						// Getting a token, and giving one back, cannot itself require a token.
						.pathMatchers(HttpMethod.POST, "/api/auth/register", "/api/auth/login", "/api/auth/refresh",
								"/api/auth/logout")
						.permitAll()
						// The collaboration server reads its own short-lived token from the WebSocket handshake.
						.pathMatchers("/ws/collab").permitAll()
						.pathMatchers("/actuator/health", "/actuator/health/**").permitAll()
						.pathMatchers("/api/stats/admin/**").hasRole("ADMIN")
						.pathMatchers("/api/**").authenticated()
						// Anything that is not a declared route is not served, authenticated or not.
						.anyExchange().denyAll())
				.oauth2ResourceServer(oauth2 -> oauth2
						.jwt(jwt -> jwt.jwtAuthenticationConverter(rolesConverter()))
						.authenticationEntryPoint(UNAUTHORIZED)
						.accessDeniedHandler(FORBIDDEN))
				.exceptionHandling(handling -> handling
						.authenticationEntryPoint(UNAUTHORIZED)
						.accessDeniedHandler(FORBIDDEN))
				.build();
	}

	/**
	 * Tokens of this platform are only good for the API. A collaboration token has the same signature and the same
	 * issuer, so without the audience check it would open every REST endpoint as well.
	 */
	@Bean
	ReactiveJwtDecoder jwtDecoder(@Value("${spring.security.oauth2.resourceserver.jwt.jwk-set-uri}") String jwkSetUri,
			AppProperties properties) {
		NimbusReactiveJwtDecoder decoder = NimbusReactiveJwtDecoder.withJwkSetUri(jwkSetUri).build();
		decoder.setJwtValidator(new DelegatingOAuth2TokenValidator<>(
				JwtValidators.createDefaultWithIssuer(properties.jwt().issuer()),
				new JwtClaimValidator<List<String>>(JwtClaimNames.AUD,
						audience -> audience != null && audience.contains(properties.jwt().audience()))));
		return decoder;
	}

	@Bean
	CorsConfigurationSource corsConfigurationSource(AppProperties properties) {
		CorsConfiguration configuration = new CorsConfiguration();
		configuration.setAllowedOrigins(properties.corsAllowedOrigins());
		configuration.setAllowedMethods(List.of("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"));
		configuration.setAllowedHeaders(List.of("Authorization", "Content-Type", "X-Request-Id"));
		configuration.setExposedHeaders(List.of("X-Request-Id", "Retry-After"));
		// The refresh cookie travels from the web app, which is served from another origin during development.
		configuration.setAllowCredentials(true);
		UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
		source.registerCorsConfiguration("/api/**", configuration);
		return source;
	}

	/** Auth writes `roles: ["USER"|"ADMIN"]`; hasRole() expects those names with the ROLE_ prefix. */
	private static ReactiveJwtAuthenticationConverterAdapter rolesConverter() {
		JwtGrantedAuthoritiesConverter authorities = new JwtGrantedAuthoritiesConverter();
		authorities.setAuthoritiesClaimName("roles");
		authorities.setAuthorityPrefix("ROLE_");
		JwtAuthenticationConverter converter = new JwtAuthenticationConverter();
		converter.setJwtGrantedAuthoritiesConverter(authorities);
		return new ReactiveJwtAuthenticationConverterAdapter(converter);
	}
}
