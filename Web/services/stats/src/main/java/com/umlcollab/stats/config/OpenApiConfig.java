package com.umlcollab.stats.config;

import io.swagger.v3.oas.models.Components;
import io.swagger.v3.oas.models.OpenAPI;
import io.swagger.v3.oas.models.info.Info;
import io.swagger.v3.oas.models.security.SecurityScheme;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

@Configuration(proxyBeanMethods = false)
class OpenApiConfig {

	@Bean
	OpenAPI statsOpenApi() {
		return new OpenAPI()
				.info(new Info().title("UML Collab — stats")
						.version("v1")
						.description("Token usage, cost and latency of the AI features, and the daily token quota. "
								+ "Public paths are served through the gateway under /api/stats; /api/stats/admin "
								+ "needs the ADMIN role."))
				.components(new Components().addSecuritySchemes("bearer",
						new SecurityScheme().type(SecurityScheme.Type.HTTP).scheme("bearer").bearerFormat("JWT")));
	}
}
