# syntax=docker/dockerfile:1
# Built from services/ai with two more build contexts (see infra/docker-compose.yml): `mlschema` is ml/schema and
# `mlprompts` is ml/prompts. The IR, lint and prompt contract package (uml_schema) is installed from them as it is,
# never copied into this service's code.
ARG PYTHON_IMAGE=python:3.11.15-slim-bookworm

FROM ${PYTHON_IMAGE} AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
WORKDIR /src
# uml_schema maps its prompt assets to ../prompts, so the two directories keep their places next to each other.
COPY --from=mlschema pyproject.toml README.md ml/schema/
COPY --from=mlschema uml_schema ml/schema/uml_schema
COPY --from=mlprompts __init__.py prompt_spec.json ml/prompts/
RUN pip install ./ml/schema
# Dependencies first, from the manifest alone, so a change to the code does not reinstall them.
COPY pyproject.toml services/ai/
RUN pip install ./services/ai
COPY app services/ai/app
RUN pip install --no-deps --force-reinstall ./services/ai \
    && python -c "from uml_schema.prompts import PROMPT_VERSION, modelling_policy; modelling_policy(); print('prompt version', PROMPT_VERSION)"

FROM ${PYTHON_IMAGE}
RUN useradd --system --uid 10001 --no-create-home app
COPY --from=build /opt/venv /opt/venv
# The fine-tuned writer's training prompt (W15.4), served unchanged: the service checks its SHA-256 at start-up when
# AI_WRITER_PROMPT=writer-ft-1.0.
COPY --from=mlprompts writer_ft.json /app/prompts/writer_ft.json
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    AI_WRITER_FT_PROMPT_FILE=/app/prompts/writer_ft.json
WORKDIR /app
USER app
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
