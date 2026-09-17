package com.umlcollab.auth.api;

import com.nimbusds.jose.jwk.JWKSet;
import com.nimbusds.jose.jwk.RSAKey;
import io.swagger.v3.oas.annotations.Operation;
import io.swagger.v3.oas.annotations.tags.Tag;
import java.util.Map;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/** Public keys of the platform: the gateway and the collaboration service verify every token against this. */
@RestController
@Tag(name = "keys", description = "Public signing keys")
class JwksController {

	private final Map<String, Object> jwks;

	JwksController(RSAKey rsaKey) {
		this.jwks = new JWKSet(rsaKey.toPublicJWK()).toJSONObject();
	}

	@Operation(summary = "JSON Web Key Set used to verify every token of the platform")
	@GetMapping("/.well-known/jwks.json")
	Map<String, Object> jwks() {
		return jwks;
	}
}
