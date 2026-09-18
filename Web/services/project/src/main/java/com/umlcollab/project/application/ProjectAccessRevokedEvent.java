package com.umlcollab.project.application;

import java.util.UUID;

/**
 * Raised when somebody loses rights on a project — removed from it, or moved down to a weaker role — and turned
 * into a call to the collaboration service only once the transaction commits, so a rolled back change never hangs
 * up on anybody.
 *
 * <p>It names the project rather than the member: closing one socket is not enough, because the tokens of everybody
 * else are still good and reconnecting is what makes the new role take effect.
 */
public record ProjectAccessRevokedEvent(UUID projectId, UUID userId) {
}
