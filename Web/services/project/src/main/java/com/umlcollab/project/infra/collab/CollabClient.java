package com.umlcollab.project.infra.collab;

import com.umlcollab.project.config.AppProperties;
import com.umlcollab.project.config.AppProperties.Collab;
import com.umlcollab.project.domain.ProjectExceptions.ConflictException;
import com.umlcollab.project.domain.ProjectExceptions.NotFoundException;
import java.time.Duration;
import java.time.Instant;
import java.util.HashMap;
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
import tools.jackson.databind.JsonNode;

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
	private static final int DOCUMENT_TIMES_BATCH = 500;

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

	/** One snapshot with the IR it holds, for a preview; the Yjs state never leaves the collaboration service. */
	public SnapshotDetail getSnapshot(UUID projectId, UUID snapshotId) {
		return call("read a snapshot",
				() -> client.get().uri(snapshotPath(projectId, snapshotId)).headers(this::internal).retrieve()
						.body(SnapshotDetail.class));
	}

	public SnapshotSummary createSnapshot(UUID projectId, UUID userId, SnapshotText text) {
		return call("create a snapshot",
				() -> client.post().uri(docPath(projectId) + "/snapshots").headers(this::internal)
						.contentType(MediaType.APPLICATION_JSON)
						.body(new TextCall(userId, text.label(), text.note())).retrieve()
						.body(SnapshotSummary.class));
	}

	/**
	 * Replaces the content of the newest manual snapshot. The collaboration service decides which one that is and
	 * answers 409 for any other, which reaches the caller as a {@link ConflictException}.
	 */
	public SnapshotSummary overwriteSnapshot(UUID projectId, UUID snapshotId, UUID userId, SnapshotText text) {
		return call("overwrite a snapshot",
				() -> client.post().uri(snapshotPath(projectId, snapshotId) + "/overwrite").headers(this::internal)
						.contentType(MediaType.APPLICATION_JSON)
						.body(new TextCall(userId, text.label(), text.note())).retrieve()
						.body(SnapshotSummary.class));
	}

	public SnapshotSummary renameSnapshot(UUID projectId, UUID snapshotId, UUID userId, SnapshotText text) {
		return call("rename a snapshot",
				() -> client.post().uri(snapshotPath(projectId, snapshotId) + "/rename").headers(this::internal)
						.contentType(MediaType.APPLICATION_JSON)
						.body(new TextCall(userId, text.label(), text.note())).retrieve()
						.body(SnapshotSummary.class));
	}

	/**
	 * Puts the document back as it was. The collaboration service writes this onto the live document, so everyone
	 * with the project open sees it without reloading. The replaced state is kept as a snapshot only when `save` is
	 * given; a null `save` is sent as null, because the collaboration service refuses a restore that does not say.
	 */
	public RestoreResult restoreSnapshot(UUID projectId, UUID snapshotId, UUID userId, SnapshotText save) {
		return call("restore a snapshot",
				() -> client.post().uri(snapshotPath(projectId, snapshotId) + "/restore").headers(this::internal)
						.contentType(MediaType.APPLICATION_JSON).body(new RestoreCall(userId, save)).retrieve()
						.body(RestoreResult.class));
	}

	/**
	 * When the diagrams of each project were last edited. It decorates a list somebody is waiting for, so it has the
	 * short deadline and never fails: without an answer the list shows the dates this service knows itself.
	 */
	public Map<UUID, Instant> documentTimes(List<UUID> projectIds) {
		Map<UUID, Instant> times = new HashMap<>();
		try {
			for (int from = 0; from < projectIds.size(); from += DOCUMENT_TIMES_BATCH) {
				List<UUID> batch = projectIds.subList(from, Math.min(from + DOCUMENT_TIMES_BATCH, projectIds.size()));
				DocumentTimes answer = signal.post().uri("/internal/docs/updated-at").headers(this::internal)
						.contentType(MediaType.APPLICATION_JSON).body(new DocumentTimesCall(batch)).retrieve()
						.body(DocumentTimes.class);
				if (answer != null && answer.updatedAt() != null) {
					times.putAll(answer.updatedAt());
				}
			}
		}
		catch (RestClientException e) {
			log.warn("The collaboration service could not say when documents were last changed", e);
		}
		return times;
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

	private static String snapshotPath(UUID projectId, UUID snapshotId) {
		return docPath(projectId) + "/snapshots/" + snapshotId;
	}

	/**
	 * One failure story for every call. Two answers say something about the request itself: a 404 (the project has
	 * no document yet, or that snapshot belongs to another project) and a 409 (a snapshot that may not be
	 * overwritten), whose code is passed on so the person is told which rule they ran into. Everything else — a
	 * refused token, a service that is down — is ours to fix and is reported as a service that is temporarily
	 * unavailable, never with the detail the collaboration service sent.
	 */
	private <T> T call(String what, Supplier<T> attempt) {
		try {
			return attempt.get();
		}
		catch (RestClientResponseException e) {
			if (e.getStatusCode() == HttpStatus.NOT_FOUND) {
				throw new NotFoundException("snapshot");
			}
			if (e.getStatusCode() == HttpStatus.CONFLICT) {
				throw new ConflictException(conflictCode(e), "The snapshot cannot be overwritten");
			}
			log.warn("The collaboration service answered {} when asked to {}", e.getStatusCode(), what);
			throw new CollabUnavailableException("The collaboration service refused to " + what, e);
		}
		catch (RestClientException e) {
			log.warn("The collaboration service could not be asked to {}", what, e);
			throw new CollabUnavailableException("The collaboration service is unavailable", e);
		}
	}

	/** Only the codes the collaboration service is known to send leave this service; anything else is a conflict. */
	private static String conflictCode(RestClientResponseException e) {
		String body = e.getResponseBodyAsString();
		for (String known : List.of(SNAPSHOT_NOT_OVERWRITABLE, SNAPSHOT_NOT_LATEST)) {
			if (body.contains("\"" + known + "\"")) {
				return known;
			}
		}
		return "conflict";
	}

	/** An automatic snapshot (before an AI turn or a restore) is the way back from it and is never overwritten. */
	public static final String SNAPSHOT_NOT_OVERWRITABLE = "snapshot-not-overwritable";

	/** Only the newest manual snapshot can be overwritten, and somebody took a newer one in the meantime. */
	public static final String SNAPSHOT_NOT_LATEST = "snapshot-not-latest";

	/** A name (required, at most 80 characters) and a note (optional, at most 500) a person gives a snapshot. */
	public record SnapshotText(String label, String note) {
	}

	record TextCall(UUID userId, String label, String note) {
	}

	record RestoreCall(UUID userId, SnapshotText save) {
	}

	/** A diagram as it was when the snapshot was taken, so snapshots can be told apart without restoring one. */
	public record SnapshotDiagram(String id, String type, String name) {
	}

	/**
	 * `reason` is manual, before_ai or before_restore; `jobId` is set only for the ones the AI service caused.
	 * `label` is null for a snapshot nobody has named yet; `parentId` is the snapshot the document stood on when this
	 * one was taken, and `head` marks the one it stands on now.
	 */
	public record SnapshotSummary(
			UUID id,
			String reason,
			String label,
			String note,
			UUID parentId,
			boolean head,
			UUID createdBy,
			Instant createdAt,
			Instant updatedAt,
			UUID jobId,
			List<SnapshotDiagram> diagrams) {
	}

	/** A snapshot with its IR: the document export the collaboration service stored next to the Yjs state. */
	public record SnapshotDetail(
			UUID id,
			String reason,
			String label,
			String note,
			UUID parentId,
			boolean head,
			UUID createdBy,
			Instant createdAt,
			Instant updatedAt,
			UUID jobId,
			List<SnapshotDiagram> diagrams,
			JsonNode ir) {
	}

	public record RestoredDiagram(String diagramId, String type, String name) {
	}

	/** `savedSnapshotId` is the snapshot of the replaced state, or null when the person chose not to keep it. */
	public record RestoreResult(UUID savedSnapshotId, UUID restoredFrom, List<RestoredDiagram> diagrams) {
	}

	record SnapshotList(List<SnapshotSummary> snapshots) {
	}

	record DocumentTimesCall(List<UUID> projectIds) {
	}

	record DocumentTimes(Map<UUID, Instant> updatedAt) {
	}
}
