package com.umlcollab.project.domain;

import java.util.List;
import java.util.Optional;
import java.util.UUID;
import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

public interface ProjectRepository extends JpaRepository<Project, UUID> {

	/** Deleted projects are invisible to the API: they answer like a project that never existed. */
	Optional<Project> findByIdAndDeletedAtIsNull(UUID id);

	@Query("""
			select new com.umlcollab.project.domain.MemberProject(
				p.id, p.name, p.ownerId, p.visibility, p.createdAt, p.updatedAt, m.role)
			from Project p
			join ProjectMember m on m.id.projectId = p.id
			where m.id.userId = :userId and p.deletedAt is null
			order by p.updatedAt desc
			""")
	List<MemberProject> findAllForMember(@Param("userId") UUID userId);
}
