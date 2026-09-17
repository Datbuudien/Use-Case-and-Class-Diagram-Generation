package com.umlcollab.project.domain;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;

public interface ProjectMemberRepository extends JpaRepository<ProjectMember, ProjectMemberId> {

	Optional<ProjectMember> findByIdProjectIdAndIdUserId(UUID projectId, UUID userId);

	List<ProjectMember> findByIdProjectIdOrderByCreatedAtAsc(UUID projectId);

	long countByIdProjectIdAndRole(UUID projectId, ProjectRole role);
}
