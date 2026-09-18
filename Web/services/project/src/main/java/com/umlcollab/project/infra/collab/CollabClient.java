package com.umlcollab.project.infra.collab;

import com.umlcollab.project.config.AppProperties;
import com.umlcollab.project.config.AppProperties.Collab;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import java.time.Duration;
import java.time.Instant;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.function.Supplier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.client.SimpleClientHttpRequestFactory;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;
import org.springframework.web.client.RestClientException;
import org.springframework.web.client.RestClientResponseException;

/**
 * The collaboration service, seen from here. Documents and their snapshots live there — there is no copy of them in
 * this database — so every snapshot call is a proxy, and the permission check has already happened before one is
 * made.
 *
 * <p>Reachable only inside the container network: the internal API is published to no host port and the gateway
 * answers 404 to every /internal path, so the shared token is the second lock rather than the only one.
 */
@Component
public class CollabClient {

	private static final Logger log = LoggerFactory.getLogger(CollabClient.class);
	private static final String INTERNAL_TOKEN_HEADER = "X-Internal-Token";

	private final RestClient client;

	/**
	 * Closing sockets is a signal, not work, and it happens while somebody waits for an answer about a membership
	 * that has already been changed. It gets a short deadline of its own so a collaboration service that hangs
	 * rather than refuses cannot hold up that answer for as long as a restore is allowed to take.
	 */
	private final RestClient signal;

	private final String internalToken;

	CollabClient(RestClient.Builder builder, AppProperties properties) {
		Collab collab = properties.collab();
		this.client = restClient(builder.clone(), collab, collab.timeout());
		this.signal = restClient(builder.clone(), collab, collab.signalTimeout());
		this.internalToken = properties.internalToken();
	}

	private static RestClient restClient(RestClient.Builder builder, Collab collab, Duration readTimeout) {
		SimpleClientHttpRequestFactory requestFactory = new SimpleClientHttpRequestFactory();
		requestFactory.setConnectTimeout(collab.connectTimeout());
		requestFactory.setReadTimeout(readTimeout);
		return builder.baseUrl(collab.baseUrl()).requestFactory(requestFactory).build();
	}

	/** Newest first, as the collaboration service orders them. */
	public List<SnapshotSummary> listSnapshots(UUID projectId) {
		SnapshotList answer = call("list snapshots",
				() -> client.get().uri(docPath(projectId) + "/snapshots").headers(this::internal).retrieve()
						.body(SnapshotList.class));
		return answer == null || answer.snapshots() == null ? List.of() : answer.snapshots();
	}

	public SnapshotSummary createSnapshot(UUID projectId, UUID userId) {
		return call("create a snapshot",
				() -> client.post().uri(docPath(projectId) + "/snapshots").headers(this::internal)
						.contentType(MediaType.APPLICATION_JSON).body(Map.of("userId", userId)).retrieve()
						.body(SnapshotSummary.class));
	}

	/**
	 * Puts the document back as it was. The collaboration service writes this onto the live document, so everyone
	 * with the project open sees it without reloading, and it takes a snapshot of the replaced state first.
	 */
	public RestoreResult restoreSnapshot(UUID projectId, UUID snapshotId, UUID userId) {
		return call("restore a snapshot",
				() -> client.post().uri(docPath(projectId) + "/snapshots/" + snapshotId + "/restore")
						.headers(this::internal).contentType(MediaType.APPLICATION_JSON)
						.body(Map.of("userId", userId)).retrieve().body(RestoreResult.class));
	}

	/**
	 * Closes every socket of a project, used when somebody loses access. Staying out is not this call's doing: the
	 * ticket they would reconnect with is minted here, from the membership that has just changed.
	 */
	public void disconnect(UUID projectId) {
		call("disconnect the sockets of a project",
				() -> signal.post().uri(docPath(projectId) + "/disconnect").headers(this::internal).retrieve()
						.toBodilessEntity());
	}

	private void internal(HttpHeaders headers) {
		headers.set(INTERNAL_TOKEN_HEADER, internalToken);
	}

	private static String docPath(UUID projectId) {
		return "/internal/docs/" + projectId;
	}

	/**
	 * One failure story for every call. A 404 is the only answer that says something about the request itself: the
	 * project has no document yet, or that snapshot belongs to another project. Everything else — a refused token,
	 * a service that is down — is ours to fix and is reported as a service that is temporarily unavailable, never
	 * with the detail the collaboration service sent.
	 */
	private <T> T call(String what, Supplier<T> attempt) {
		try {
			return attempt.get();
		}
		catch (RestClientResponseException e) {
			if (e.getStatusCode() == HttpStatus.NOT_FOUND) {
				throw new NotFoundException("snapshot");
			}
			log.warn("The collaboration service answered {} when asked to {}", e.getStatusCode(), what);
			throw new CollabUnavailableException("The collaboration service refused to " + what, e);
		}
		catch (RestClientException e) {
			log.warn("The collaboration service could not be asked to {}", what, e);
			throw new CollabUnavailableException("The collaboration service is unavailable", e);
		}
	}

	/** A diagram as it was when the snapshot was taken, so snapshots can be told apart without restoring one. */
	public record SnapshotDiagram(String id, String type, String name) {
	}

	/** `reason` is manual, before_ai or before_restore; `jobId` is set only for the ones the AI service caused. */
	public record SnapshotSummary(
			UUID id,
			String reason,
			UUID createdBy,
			Instant createdAt,
			UUID jobId,
			List<SnapshotDiagram> diagrams) {
	}

	public record RestoredDiagram(String diagramId, String type, String name) {
	}

	/** `snapshotId` is the snapshot of the state that was replaced, which makes a restore itself undoable. */
	public record RestoreResult(UUID snapshotId, UUID restoredFrom, List<RestoredDiagram> diagrams) {
	}

	record SnapshotList(List<SnapshotSummary> snapshots) {
	}
}
