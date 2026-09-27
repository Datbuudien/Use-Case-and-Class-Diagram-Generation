"""Deterministic requirements deduplication with auditable embedding fallback."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import os
import re
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any, Protocol

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field

from .judging import load_candidates
from .provider import API_ROOT, provider_error
from .storage import _atomic_json, _file_lock, _read_jsonl, _sha256
from .types import ProviderError, QuotaScope


def _stable(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class DedupConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1)
    provider: str = Field(min_length=1)
    embeddingModels: list[str] = Field(min_length=1)
    cosineThreshold: float = Field(gt=0, lt=1)
    autoDuplicateJaccardThreshold: float = Field(gt=0, le=1)
    minhashPermutations: int = Field(ge=32, le=512)
    shingleWidth: int = Field(ge=1, le=10)
    batchSize: int = Field(ge=1, le=100)
    requestTimeoutSeconds: float = Field(gt=0, le=300)


def load_dedup_config(path: Path) -> DedupConfig:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError("dedup config must be an object")
    config = DedupConfig.model_validate(raw)
    if len(config.embeddingModels) != len(set(config.embeddingModels)):
        raise ValueError("dedup embedding model IDs must be unique")
    return config


def normalize_requirements(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return " ".join(re.findall(r"[a-z0-9]+", normalized))


def shingles(text: str, width: int = 5) -> set[str]:
    tokens = normalize_requirements(text).split()
    if not tokens:
        return set()
    if len(tokens) < width:
        return {" ".join(tokens)}
    return {" ".join(tokens[index : index + width]) for index in range(len(tokens) - width + 1)}


def exact_jaccard(left: set[str], right: set[str]) -> float:
    if not left and not right:
        return 1.0
    return len(left & right) / len(left | right) if left or right else 0.0


def minhash_signature(values: set[str], permutations: int = 128) -> tuple[int, ...]:
    if not values:
        return tuple(0 for _ in range(permutations))
    result: list[int] = []
    for seed in range(permutations):
        prefix = seed.to_bytes(4, "big") + b"\0"
        result.append(
            min(int.from_bytes(hashlib.sha256(prefix + value.encode("utf-8")).digest()[:8], "big") for value in values)
        )
    return tuple(result)


def minhash_similarity(left: tuple[int, ...], right: tuple[int, ...]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("MinHash signatures must have the same non-zero length")
    return sum(a == b for a, b in zip(left, right, strict=True)) / len(left)


def cosine_similarity(left: list[float], right: list[float]) -> float:
    if len(left) != len(right) or not left:
        raise ValueError("embedding vectors must have the same non-zero dimension")
    dot = sum(a * b for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        raise ValueError("embedding vector norm must be non-zero")
    return dot / (left_norm * right_norm)


class EmbeddingClient(Protocol):
    async def health(self, model_id: str) -> dict[str, Any]: ...

    async def embed(self, model_id: str, texts: list[str], *, batch_size: int) -> tuple[list[list[float]], list[dict[str, Any]]]: ...

    async def close(self) -> None: ...


class GoogleEmbeddingClient:
    """Small Google embedding client; credentials never enter persisted records."""

    def __init__(self, api_key: str, *, timeout: float = 120, client: httpx.AsyncClient | None = None) -> None:
        self._api_key = api_key
        self._owns_client = client is None
        self._client = client or httpx.AsyncClient(timeout=timeout)

    @property
    def _headers(self) -> dict[str, str]:
        return {"Content-Type": "application/json", "x-goog-api-key": self._api_key}

    async def health(self, model_id: str) -> dict[str, Any]:
        started = time.perf_counter()
        try:
            response = await self._client.get(f"{API_ROOT}/models/{model_id}", headers=self._headers)
            detail = "model metadata available" if response.is_success else str(provider_error(response))
            return {
                "modelId": model_id,
                "ok": response.is_success,
                "statusCode": response.status_code,
                "detail": detail,
                "latencyMs": round((time.perf_counter() - started) * 1000),
            }
        except httpx.RequestError as error:
            return {
                "modelId": model_id,
                "ok": False,
                "statusCode": None,
                "detail": type(error).__name__,
                "latencyMs": round((time.perf_counter() - started) * 1000),
            }

    @staticmethod
    def _request(model_id: str, text: str) -> dict[str, Any]:
        request: dict[str, Any] = {
            "model": f"models/{model_id}",
            "content": {"parts": [{"text": text}]},
        }
        if model_id == "gemini-embedding-001":
            request["taskType"] = "SEMANTIC_SIMILARITY"
        return request

    async def _batch(self, model_id: str, texts: list[str]) -> tuple[list[list[float]], list[dict[str, Any]]]:
        payload = {"requests": [self._request(model_id, text) for text in texts]}
        input_hash = _hash_text(_stable(texts))
        attempts: list[dict[str, Any]] = []
        for round_number in range(1, 4):
            started = time.perf_counter()
            try:
                response = await self._client.post(
                    f"{API_ROOT}/models/{model_id}:batchEmbedContents",
                    headers=self._headers,
                    json=payload,
                )
            except httpx.RequestError as error:
                attempts.append(
                    {
                        "modelId": model_id,
                        "round": round_number,
                        "status": "transport_error",
                        "statusCode": None,
                        "inputHash": input_hash,
                        "inputCount": len(texts),
                        "latencyMs": round((time.perf_counter() - started) * 1000),
                        "reason": type(error).__name__,
                    }
                )
                if round_number < 3:
                    continue
                raise ProviderError(type(error).__name__) from error
            latency = round((time.perf_counter() - started) * 1000)
            if response.is_success:
                body = response.json()
                embeddings = body.get("embeddings")
                if not isinstance(embeddings, list) or len(embeddings) != len(texts):
                    raise ProviderError("embedding response count mismatch")
                vectors: list[list[float]] = []
                for item in embeddings:
                    values = item.get("values") if isinstance(item, dict) else None
                    if not isinstance(values, list) or not values or not all(isinstance(value, (int, float)) for value in values):
                        raise ProviderError("embedding response contains a malformed vector")
                    vectors.append([float(value) for value in values])
                dimensions = {len(vector) for vector in vectors}
                if len(dimensions) != 1:
                    raise ProviderError("embedding response dimensions differ")
                attempts.append(
                    {
                        "modelId": model_id,
                        "round": round_number,
                        "status": "success",
                        "statusCode": response.status_code,
                        "inputHash": input_hash,
                        "inputCount": len(texts),
                        "outputHash": _hash_text(_stable(vectors)),
                        "dimension": len(vectors[0]),
                        "latencyMs": latency,
                        "reason": None,
                    }
                )
                return vectors, attempts
            error = provider_error(response)
            attempts.append(
                {
                    "modelId": model_id,
                    "round": round_number,
                    "status": "provider_error",
                    "statusCode": response.status_code,
                    "inputHash": input_hash,
                    "inputCount": len(texts),
                    "latencyMs": latency,
                    "reason": str(error),
                    "quotaScope": error.quota_scope.value,
                    "retryAfterSeconds": error.retry_after_seconds,
                }
            )
            retryable = response.status_code >= 500 or (
                response.status_code == 429 and error.quota_scope != QuotaScope.DAY
            )
            if retryable and round_number < 3:
                delay = error.retry_after_seconds or 0
                if delay > 60:
                    raise error
                if delay:
                    await asyncio.sleep(delay)
                continue
            raise error
        raise ProviderError("embedding attempts exhausted")

    async def embed(self, model_id: str, texts: list[str], *, batch_size: int) -> tuple[list[list[float]], list[dict[str, Any]]]:
        vectors: list[list[float]] = []
        attempts: list[dict[str, Any]] = []
        for start in range(0, len(texts), batch_size):
            batch_vectors, batch_attempts = await self._batch(model_id, texts[start : start + batch_size])
            vectors.extend(batch_vectors)
            attempts.extend(batch_attempts)
        return vectors, attempts

    async def close(self) -> None:
        if self._owns_client:
            await self._client.aclose()


@dataclass(frozen=True)
class Candidate:
    sample_id: str
    sample_hash: str
    requirements: str
    requirements_hash: str
    domain: str
    size: str
    style: str
    scores: dict[str, int]
    warnings: int
    judge_source: str
    judge_model: str

    @property
    def rank(self) -> tuple[float, int, int, str]:
        values = list(self.scores.values())
        return (sum(values) / len(values), min(values), -self.warnings, self.sample_id)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return _read_jsonl(path)


def load_adjudicated_candidates(dataset_dir: Path, adjudication_path: Path) -> tuple[list[Candidate], str, str]:
    samples, source_manifest_hash = load_candidates(dataset_dir)
    adjudication = json.loads(adjudication_path.read_text(encoding="utf-8"))
    final = adjudication.get("finalAdjudication")
    if adjudication.get("sourceManifestSha256") != source_manifest_hash:
        raise ValueError("adjudication source manifest hash drift")

    source_hashes = {str(sample["id"]): digest for sample, digest in samples}
    decisions = adjudication.get("decisions")
    if isinstance(decisions, list):
        # Generated adjudication: nothing may remain unresolved, and a sample the
        # judges rejected is removed from this version rather than deduplicated.
        if not isinstance(final, dict) or final.get("unresolved") != 0 or adjudication.get("unresolvedSampleIds"):
            raise ValueError("dedup requires an adjudication with zero unresolved samples")
        by_id = {str(row.get("sampleId")): row for row in decisions}
        if len(by_id) != len(decisions) or set(by_id) != set(source_hashes):
            raise ValueError("generated adjudication decisions are incomplete or duplicated")
        counts = Counter(str(row.get("decision")) for row in decisions)
        if set(counts) - {"accepted", "rejected"} or final != {
            "accepted": counts["accepted"],
            "rejected": counts["rejected"],
            "unresolved": 0,
        }:
            raise ValueError("generated adjudication counts do not match its decisions")
        if not counts["accepted"]:
            raise ValueError("dedup requires at least one accepted candidate")
        result: list[Candidate] = []
        for sample, sample_hash in samples:
            sample_id = str(sample["id"])
            decision = by_id[sample_id]
            if decision.get("sampleSha256") != sample_hash:
                raise ValueError(f"generated adjudication evidence mismatch: {sample_id}")
            if decision.get("decision") != "accepted":
                continue
            selected = decision.get("selectedVerdict")
            if not isinstance(selected, dict) or not isinstance(selected.get("assessment"), dict):
                raise ValueError(f"generated adjudication selected verdict missing: {sample_id}")
            assessment = selected["assessment"]
            requirements = str(sample["requirements"])
            result.append(
                Candidate(
                    sample_id=sample_id,
                    sample_hash=sample_hash,
                    requirements=requirements,
                    requirements_hash=_hash_text(normalize_requirements(requirements)),
                    domain=str(sample["domain"]),
                    size=str(sample["size"]),
                    style=str(sample["style"]),
                    scores={key: int(value) for key, value in assessment["scores"].items()},
                    warnings=len(assessment["warnings"]),
                    judge_source=str(selected["role"]),
                    judge_model=str(selected["modelId"]),
                )
            )
        return result, source_manifest_hash, _sha256(adjudication_path)

    if final != {"accepted": len(samples), "rejected": 0, "unresolved": 0}:
        raise ValueError("dedup requires every source candidate to have final accepted adjudication")
    selected: dict[str, tuple[dict[str, Any], str]] = {}
    evidence = (
        ("screen", dataset_dir / "judge-v1" / "verdicts.jsonl"),
        ("strong", dataset_dir / "judge-strong-v1" / "verdicts.jsonl"),
        ("fallback", dataset_dir / "judge-fallback-v1" / "verdicts.jsonl"),
    )
    for source, path in evidence:
        for row in _load_jsonl(path):
            sample_id = str(row.get("sampleId"))
            if sample_id not in source_hashes or row.get("sampleSha256") != source_hashes[sample_id]:
                raise ValueError(f"judge evidence hash mismatch: {sample_id}")
            if source == "screen" or row.get("decision") == "accepted":
                selected[sample_id] = (row, source)
    if set(selected) != set(source_hashes) or any(row["decision"] != "accepted" for row, _ in selected.values()):
        raise ValueError("final accepted judge evidence is incomplete")

    result: list[Candidate] = []
    for sample, sample_hash in samples:
        sample_id = str(sample["id"])
        verdict, source = selected[sample_id]
        assessment = verdict["assessment"]
        requirements = str(sample["requirements"])
        result.append(
            Candidate(
                sample_id=sample_id,
                sample_hash=sample_hash,
                requirements=requirements,
                requirements_hash=_hash_text(normalize_requirements(requirements)),
                domain=str(sample["domain"]),
                size=str(sample["size"]),
                style=str(sample["style"]),
                scores={key: int(value) for key, value in assessment["scores"].items()},
                warnings=len(assessment["warnings"]),
                judge_source=source,
                judge_model=str(verdict["modelId"]),
            )
        )
    return result, source_manifest_hash, _sha256(adjudication_path)


def choose_winner(candidates: list[Candidate]) -> Candidate:
    # Higher quality wins; stable lower sample ID breaks a complete tie.
    return sorted(candidates, key=lambda item: (-item.rank[0], -item.rank[1], -item.rank[2], item.sample_id))[0]


class _DisjointSet:
    def __init__(self, values: list[str]) -> None:
        self.parent = {value: value for value in values}

    def find(self, value: str) -> str:
        while self.parent[value] != value:
            self.parent[value] = self.parent[self.parent[value]]
            value = self.parent[value]
        return value

    def union(self, left: str, right: str) -> None:
        a, b = self.find(left), self.find(right)
        if a != b:
            self.parent[max(a, b)] = min(a, b)


class DedupRunner:
    def __init__(self, config: DedupConfig, *, client: EmbeddingClient | None = None) -> None:
        self.config = config
        self.client = client

    @staticmethod
    def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(path.suffix + ".tmp")
        temporary.write_text("".join(_stable(row) + "\n" for row in rows), encoding="utf-8", newline="\n")
        os.replace(temporary, path)

    @staticmethod
    def _append_attempts(path: Path, lock: Path, rows: list[dict[str, Any]]) -> None:
        with _file_lock(lock):
            existing = {row.get("attemptId") for row in _read_jsonl(path)}
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                for row in rows:
                    base = {"role": "embedding", "task": "requirements_dedup", **row}
                    base["attemptId"] = _hash_text(_stable(base))
                    if base["attemptId"] not in existing:
                        handle.write(_stable(base) + "\n")
                        existing.add(base["attemptId"])
                handle.flush()
                os.fsync(handle.fileno())

    async def _embeddings(
        self,
        candidates: list[Candidate],
        output_dir: Path,
        source_manifest_hash: str,
    ) -> tuple[str | None, dict[str, list[float]], list[dict[str, Any]]]:
        embeddings_path = output_dir / "embeddings.jsonl"
        metadata_path = output_dir / "embedding-metadata.json"
        if embeddings_path.is_file() and metadata_path.is_file():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            rows = _read_jsonl(embeddings_path)
            if (
                metadata.get("sourceManifestSha256") == source_manifest_hash
                and metadata.get("count") == len(candidates)
                and {row.get("sampleId") for row in rows} == {item.sample_id for item in candidates}
            ):
                if metadata.get("dedupVersion") != self.config.version:
                    metadata["dedupVersion"] = self.config.version
                    _atomic_json(metadata_path, metadata)
                return str(metadata["modelId"]), {str(row["sampleId"]): row["values"] for row in rows}, metadata.get("health", [])
            raise ValueError("cached embedding evidence does not match the source candidates")
        if self.client is None:
            return None, {}, []

        health: list[dict[str, Any]] = []
        texts = [candidate.requirements for candidate in candidates]
        for model_id in self.config.embeddingModels:
            result = await self.client.health(model_id)
            health.append(result)
            if not result["ok"]:
                continue
            try:
                vectors, attempts = await self.client.embed(model_id, texts, batch_size=self.config.batchSize)
            except ProviderError as error:
                self._append_attempts(
                    output_dir / "attempts.jsonl",
                    output_dir / ".dedup-write.lock",
                    [{"modelId": model_id, "status": "model_failed", "reason": str(error)}],
                )
                continue
            self._append_attempts(output_dir / "attempts.jsonl", output_dir / ".dedup-write.lock", attempts)
            rows = []
            for candidate, vector in zip(candidates, vectors, strict=True):
                rows.append(
                    {
                        "sampleId": candidate.sample_id,
                        "requirementsSha256": candidate.requirements_hash,
                        "modelId": model_id,
                        "dimension": len(vector),
                        "vectorSha256": _hash_text(_stable(vector)),
                        "values": vector,
                    }
                )
            self._write_jsonl(embeddings_path, rows)
            _atomic_json(
                metadata_path,
                {
                    "dedupVersion": self.config.version,
                    "sourceManifestSha256": source_manifest_hash,
                    "modelId": model_id,
                    "count": len(rows),
                    "dimension": len(vectors[0]),
                    "health": health,
                },
            )
            return model_id, {row["sampleId"]: row["values"] for row in rows}, health
        return None, {}, health

    async def run(self, dataset_dir: Path, adjudication_path: Path, output_dir: Path) -> dict[str, Any]:
        output_dir.mkdir(parents=True, exist_ok=True)
        candidates, source_hash, adjudication_hash = load_adjudicated_candidates(dataset_dir, adjudication_path)
        by_id = {item.sample_id: item for item in candidates}
        shingle_sets = {item.sample_id: shingles(item.requirements, self.config.shingleWidth) for item in candidates}
        signatures = {
            item.sample_id: minhash_signature(shingle_sets[item.sample_id], self.config.minhashPermutations)
            for item in candidates
        }
        model_id, vectors, health = await self._embeddings(candidates, output_dir, source_hash)
        pairs: list[dict[str, Any]] = []
        duplicate_edges: list[dict[str, Any]] = []
        review_queue: list[dict[str, Any]] = []
        groups = _DisjointSet([item.sample_id for item in candidates])
        for left, right in combinations(candidates, 2):
            lexical = exact_jaccard(shingle_sets[left.sample_id], shingle_sets[right.sample_id])
            estimated = minhash_similarity(signatures[left.sample_id], signatures[right.sample_id])
            cosine = cosine_similarity(vectors[left.sample_id], vectors[right.sample_id]) if model_id else None
            exact_duplicate = left.requirements_hash == right.requirements_hash
            embedding_candidate = cosine is not None and cosine > self.config.cosineThreshold
            lexical_confirmation = lexical >= self.config.autoDuplicateJaccardThreshold
            # Cosine is deliberately never deletion authority: domain templates
            # can be semantically close while encoding distinct workflows. It
            # creates a human-review queue. Exact/near-verbatim text is the only
            # automatic duplicate signal in both embedding and fallback modes.
            is_duplicate = exact_duplicate or lexical_confirmation
            reason = "exact_requirements" if exact_duplicate else "near_verbatim_jaccard"
            row = {
                "left": left.sample_id,
                "right": right.sample_id,
                "sameDomain": left.domain == right.domain,
                "minhash": round(estimated, 6),
                "jaccard": round(lexical, 6),
                "cosine": round(cosine, 6) if cosine is not None else None,
                "embeddingCandidate": embedding_candidate,
                "lexicalConfirmation": lexical_confirmation,
                "duplicate": is_duplicate,
                "humanReview": bool(embedding_candidate and not is_duplicate),
                "reason": reason if is_duplicate else None,
            }
            pairs.append(row)
            if is_duplicate:
                duplicate_edges.append(row)
                groups.union(left.sample_id, right.sample_id)
            elif row["humanReview"]:
                review_queue.append(row)

        clusters: dict[str, list[Candidate]] = {}
        for candidate in candidates:
            clusters.setdefault(groups.find(candidate.sample_id), []).append(candidate)
        removed: list[dict[str, Any]] = []
        kept: list[str] = []
        for members in clusters.values():
            winner = choose_winner(members)
            kept.append(winner.sample_id)
            for member in members:
                if member.sample_id == winner.sample_id:
                    continue
                evidence = [
                    row
                    for row in duplicate_edges
                    if member.sample_id in {row["left"], row["right"]}
                    and winner.sample_id in {row["left"], row["right"]}
                ]
                removed.append(
                    {
                        "sampleId": member.sample_id,
                        "keptSampleId": winner.sample_id,
                        "cluster": sorted(item.sample_id for item in members),
                        "evidence": evidence,
                        "discardedJudge": {
                            "source": member.judge_source,
                            "modelId": member.judge_model,
                            "scores": member.scores,
                            "warnings": member.warnings,
                        },
                        "keptJudge": {
                            "source": winner.judge_source,
                            "modelId": winner.judge_model,
                            "scores": winner.scores,
                            "warnings": winner.warnings,
                        },
                    }
                )
        kept.sort()
        removed.sort(key=lambda row: row["sampleId"])
        self._write_jsonl(output_dir / "pairs.jsonl", pairs)
        self._write_jsonl(output_dir / "duplicates.jsonl", removed)
        self._write_jsonl(output_dir / "review_queue.jsonl", review_queue)
        _atomic_json(
            output_dir / "selection.json",
            {
                "keptSampleIds": kept,
                "removedSampleIds": [row["sampleId"] for row in removed],
                "sourceFilesPreserved": True,
            },
        )

        files: dict[str, dict[str, Any]] = {}
        for path in sorted(output_dir.iterdir()):
            if path.is_file() and not path.name.endswith(".lock") and path.name not in {"manifest.json", "report.md"}:
                files[path.name] = {"sha256": _sha256(path), "bytes": path.stat().st_size}
        highest = sorted(pairs, key=lambda row: (row["cosine"] if row["cosine"] is not None else row["jaccard"]), reverse=True)[:10]
        manifest = {
            "dedupVersion": self.config.version,
            "sourceManifestSha256": source_hash,
            "adjudicationSha256": adjudication_hash,
            "sourceCount": len(candidates),
            "kept": len(kept),
            "removed": len(removed),
            "embeddingModel": model_id,
            "mode": "embedding" if model_id else "local-fallback",
            "cosineThreshold": self.config.cosineThreshold,
            "autoDuplicateJaccardThreshold": self.config.autoDuplicateJaccardThreshold,
            "minhashPermutations": self.config.minhashPermutations,
            "shingleWidth": self.config.shingleWidth,
            "pairCount": len(pairs),
            "duplicateEdgeCount": len(duplicate_edges),
            "embeddingCandidateCount": sum(bool(row["embeddingCandidate"]) for row in pairs),
            "humanReviewCount": len(review_queue),
            "health": health,
            "files": files,
            "promotionReady": False,
            "nextGate": "Sampled human review, then version the approved dataset.",
        }
        _atomic_json(output_dir / "manifest.json", manifest)
        lines = [
            f"# Dedup {self.config.version} report",
            "",
            f"- Source/adjudicated candidates: {len(candidates)}/{len(candidates)}",
            f"- Mode: {manifest['mode']}",
            f"- Embedding model: {model_id or 'unavailable'}",
            f"- Pair comparisons: {len(pairs)}",
            f"- Duplicate edges: {len(duplicate_edges)}",
            f"- Embedding candidates queued for human review: {manifest['humanReviewCount']}",
            f"- Kept/removed: {len(kept)}/{len(removed)}",
            f"- Source candidate files preserved: yes",
            f"- Promotion ready: no (sampled human review remains)",
            "",
            "## Highest-similarity pairs",
            "",
        ]
        for row in highest:
            measure = f"cosine={row['cosine']}" if row["cosine"] is not None else f"jaccard={row['jaccard']}"
            lines.append(
                f"- {row['left']} / {row['right']}: {measure}; "
                f"embedding-candidate={str(row['embeddingCandidate']).lower()}; "
                f"lexical-confirmation={str(row['lexicalConfirmation']).lower()}; "
                f"human-review={str(row['humanReview']).lower()}; "
                f"duplicate={str(row['duplicate']).lower()}"
            )
        lines.extend(["", "## Removed records", ""])
        lines.extend(
            [f"- {row['sampleId']} -> {row['keptSampleId']} ({row['evidence'][0]['reason'] if row['evidence'] else 'transitive cluster'})" for row in removed]
            or ["- none"]
        )
        (output_dir / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        return manifest


__all__ = [
    "DedupConfig",
    "DedupRunner",
    "GoogleEmbeddingClient",
    "choose_winner",
    "cosine_similarity",
    "exact_jaccard",
    "load_dedup_config",
    "minhash_signature",
    "minhash_similarity",
    "normalize_requirements",
    "shingles",
]
