package com.umlcollab.project.application;

import java.util.UUID;

/** Reauthenticate this member after a role change or removal commits. */
public record ProjectAccessChangedEvent(UUID projectId, UUID userId) {
}
