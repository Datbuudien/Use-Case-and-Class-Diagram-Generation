"""Export finished AI jobs, anonymised, as JSON Lines for failure analysis.

    DATABASE_URL=postgresql://ai_svc:<AI_DB_PASSWORD>@localhost:5432/uml \
        py scripts/export_jobs.py --since 2026-10-01 --out <path>/jobs.jsonl

Prompts and every free-text value are masked (e-mail, URL, phone, personal name); users and projects appear only as
keyed hashes (set EXPORT_SALT to keep them comparable across exports). Fields: app/analysis/job_export.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

# Runs from a checkout without installing the service: the `app` package sits next to this directory.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.analysis.job_export import main

if __name__ == "__main__":
    sys.exit(main())
