package com.umlcollab.project.domain;

import java.time.Instant;
import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ShareLinkRepository extends JpaRepository<ShareLink, UUID> {

	Optional<ShareLink> findByTokenHash(String tokenHash);

	Optional<ShareLink> findByIdAndProjectId(UUID id, UUID projectId);

	List<ShareLink> findByProjectIdOrderByCreatedAtDesc(UUID projectId);

	long countByProjectIdAndRevokedAtIsNullAndExpiresAtAfter(UUID projectId, Instant now);
}
