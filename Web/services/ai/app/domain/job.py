"""Job vocabulary: what a client asks for, the states a job goes through and the progress stages it reports."""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

DiagramType = Literal["usecase", "class"]
DIAGRAM_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"
DIAGRAM_ORDER: tuple[DiagramType, ...] = ("usecase", "class")


class JobTask(StrEnum):
    GENERATE = "generate"
    EDIT = "edit"


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def active(self) -> bool:
        return self in (JobStatus.QUEUED, JobStatus.RUNNING)


ACTIVE_STATUSES = (JobStatus.QUEUED.value, JobStatus.RUNNING.value)


class Stage(StrEnum):
    """Progress stages, in the order a client sees them; the last one is always done, failed or cancelled."""

    QUEUED = "queued"
    GENERATING_USECASE = "generating_usecase"
    REPAIRING = "repairing"
    GENERATING_CLASS = "generating_class"
    # A job asked with `review`: the diagrams are ready and wait for the person to approve or discard them.
    REVIEW = "review"
    APPLYING = "applying"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def terminal(self) -> bool:
        return self in (Stage.DONE, Stage.FAILED, Stage.CANCELLED)

    @staticmethod
    def generating(diagram: DiagramType) -> Stage:
        return Stage.GENERATING_USECASE if diagram == "usecase" else Stage.GENERATING_CLASS


class ErrorCode(StrEnum):
    # The model answered something other than one diagram JSON object, twice.
    INVALID_OUTPUT = "invalid-output"
    LINT_UNRECOVERABLE = "lint-unrecoverable"
    # An edit whose final answer is the diagram as it already was: nothing to write, and saying "done" would be false.
    NO_CHANGE = "no-change"
    TOO_LARGE = "too-large"
    MODEL_TIMEOUT = "model-timeout"
    MODEL_ERROR = "model-error"
    JOB_TIMEOUT = "job-timeout"
    DIAGRAM_NOT_FOUND = "diagram-not-found"
    # diagramIds named a diagram of the other kind.
    WRONG_DIAGRAM_TYPE = "wrong-diagram-type"
    # Somebody edited the diagram while the model worked on an earlier copy; replacing it would undo their change.
    DOCUMENT_CHANGED = "document-changed"
    QUOTA_EXCEEDED = "quota-exceeded"
    COLLAB_UNAVAILABLE = "collab-unavailable"
    APPLY_FAILED = "apply-failed"
    INTERRUPTED = "interrupted"
    # A proposal nobody approved or discarded in time (AI_REVIEW_TTL_S).
    REVIEW_EXPIRED = "review-expired"
    INTERNAL = "internal"


class StepOutcome(StrEnum):
    """What became of one model call."""

    ACCEPTED = "accepted"  # valid; the diagram went on to apply
    # repair gave up (rounds used, or the model repeated itself) with only mild lint errors left: applied, and the
    # errors are the job's warnings
    ACCEPTED_WITH_WARNINGS = "accepted-with-warnings"
    REPAIR = "repair"  # parsed, but schema/lint errors sent it to a repair round, or failed the job after the last
    REJECTED = "rejected"  # not one diagram JSON object (prose, fence, envelope, broken JSON)
    TOO_LARGE = "too-large"
    TIMEOUT = "timeout"
    ERROR = "error"


class EditStepStatus(StrEnum):
    """What became of one step of an edit message split into steps (pipeline.edit_split)."""

    PENDING = "pending"  # not reached (yet, or ever: a step before it failed)
    RUNNING = "running"
    CHANGED = "changed"
    # The model gave the diagram back as it was: recorded, not fatal; the next step works on the same diagram.
    UNCHANGED = "unchanged"
    FAILED = "failed"


class RequirementsSource(StrEnum):
    """Where the requirements of an edit came from (a generate always uses its own prompt)."""

    PROMPT = "prompt"
    REQUEST = "request"
    PREVIOUS_JOB = "previous-job"
    INSTRUCTION = "instruction"


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class CreateJobRequest(_CamelModel):
    project_id: UUID
    task: JobTask
    prompt: str = Field(min_length=1)
    language: Literal["vi", "en"]
    targets: list[DiagramType] | None = Field(default=None, min_length=1, max_length=2)
    # Diagram ids are the nanoid keys of the collaboration document.
    diagram_id: str | None = Field(default=None, pattern=DIAGRAM_ID_PATTERN)
    # Generate only: the diagram each kind is written into, e.g. tabs the editor has just created ("new tabs").
    # A kind without an entry goes to the project's first diagram of that kind (created when there is none).
    diagram_ids: dict[DiagramType, Annotated[str, Field(pattern=DIAGRAM_ID_PATTERN)]] | None = Field(
        default=None, min_length=1
    )
    # Edit only: the requirements the diagram answers. Without it, the prompt of the project's last successful
    # generate job is used, and failing that the instruction itself.
    requirements: str | None = Field(default=None, min_length=1)
    # Stop before writing: the job ends its model work at stage `review` with the change set an apply would make,
    # and writes only when approved (POST /ai/jobs/{id}/approve). Without it the diagrams are written at once.
    review: bool = False


class ApproveRequest(_CamelModel):
    """Write the proposal; `diagrams` keeps only some of a generate's diagrams (all when left out)."""

    diagrams: list[DiagramType] | None = Field(default=None, min_length=1, max_length=2)


class ProposedDiagram(_CamelModel):
    type: DiagramType
    # Null when the apply would create the diagram (the project has none of that kind yet).
    diagram_id: str | None


class ProposalView(_CamelModel):
    """What apply would change, computed by the collaboration service on a copy of the document."""

    change_set: list[dict[str, Any]]
    diagrams: list[ProposedDiagram]
    expires_at: str


class CreateJobResponse(_CamelModel):
    job_id: UUID


class EditStepRef(_CamelModel):
    """One step of a split edit, as progress events and a failure name it: step `index` (from 1) of `total`."""

    index: int
    total: int
    # The step as stored (contacts masked unless AI_STORE_RAW_PROMPT), like the job's prompt.
    text: str


class EditStepView(_CamelModel):
    index: int
    text: str
    status: EditStepStatus


class JobError(_CamelModel):
    code: str
    message: str
    lint_errors: list[dict[str, Any]] | None = None
    # A split edit that failed in one of its steps: which one (nothing was written). Left out when there is none, so
    # the error reads exactly as the `failed` event carried it.
    step: EditStepRef | None = Field(default=None, exclude_if=lambda value: value is None)


class StepView(_CamelModel):
    seq: int
    step: str
    attempt: int
    # The alias asked for, and the model that actually answered (they differ after a LiteLLM fallback).
    requested_model: str | None
    model: str
    outcome: StepOutcome | None
    error_code: str | None
    tokens_in: int
    tokens_out: int
    latency_ms: int
    cache_hit: bool | None
    cost_usd: float | None
    fallback: bool | None
    lint_errors: list[dict[str, Any]]
    fixes: list[str]


class JobView(_CamelModel):
    id: UUID
    project_id: UUID
    task: JobTask
    targets: list[DiagramType]
    diagram_id: str | None
    diagram_ids: dict[str, str]
    language: str
    status: JobStatus
    stage: Stage
    prompt: str
    anonymized: bool
    requirements_source: RequirementsSource | None
    prompt_version: str
    model_alias: str
    snapshot_id: UUID | None
    change_set: list[dict[str, Any]] | None
    # Succeeded with lint errors repair could not remove but that do not stop a diagram from being used (uml_schema
    # lint entries `{code, path, message}`); None when there were none.
    warnings: list[dict[str, Any]] | None
    error: JobError | None
    steps: list[StepView]
    created_at: str
    started_at: str | None
    finished_at: str | None
    review: bool = False
    # Present while the job waits at stage `review`.
    proposal: ProposalView | None = None
    # An edit message the pipeline split into two or more steps, each with what became of it; None otherwise.
    edit_steps: list[EditStepView] | None = None


class JobSummary(_CamelModel):
    id: UUID
    project_id: UUID
    task: JobTask
    status: JobStatus
    stage: Stage
    prompt: str = Field(description="First 120 characters of the stored prompt")
    prompt_truncated: bool = Field(
        default=False, description="The stored prompt is longer: GET /ai/jobs/{id} returns all of it"
    )
    created_at: str
    finished_at: str | None


class JobPage(_CamelModel):
    items: list[JobSummary]
    page: int
    size: int
    total: int
