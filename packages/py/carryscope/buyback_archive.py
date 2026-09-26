"""Portable, verified evidence exports; never deletes database records."""

import gzip
import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from .buyback_store import _digest, _stamp
from .models import (
    BuybackCaptureRun,
    BuybackExecution,
    BuybackExecutionRawEvidence,
    BuybackRunRawEvidence,
)


def verify_archive(path: Path, expected_sha256: str) -> dict[str, Any]:
    """Check transport bytes, embedded evidence identities and manifest membership."""
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != expected_sha256:
            raise ValueError("archive SHA256 mismatch")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        header = json.loads(next(stream))
        if header.get("schema") != "carryscope-buybacks-v1":
            raise ValueError("unsupported archive schema")
        observed = []
        for line in stream:
            row = json.loads(line)
            if row["id"] != _digest({"normalized": row["normalized"], "raw_fill": row["raw_fill"]}):
                raise ValueError("execution evidence hash mismatch")
            observed.append(row["id"])
        if observed != header["run"]["event_ids"] or len(set(observed)) != len(observed):
            raise ValueError("archive membership mismatch")
    return {"status": "VERIFIED", "run_id": header["run"]["id"], "events": len(observed),
            "sha256": expected_sha256, "bytes": path.stat().st_size}


def export_archive(engine: Engine, run_id: str, directory: Path) -> dict[str, Any]:
    """Export one immutable capture, omitting credentials and unrelated application data."""
    directory.mkdir(parents=True, exist_ok=True)
    with Session(engine) as session:
        run = session.get(BuybackCaptureRun, run_id)
        if run is None:
            raise ValueError("capture run not found")
        run_raw = session.get(BuybackRunRawEvidence, run_id)
        if run.raw_evidence_sha256 is not None and run_raw is None:
            raise ValueError("capture-level raw evidence is outside local retention")
        # The filename derives from a digest rather than provider-controlled strings.
        path = directory / f"buybacks-{_digest(run.id)}.jsonl.gz"
        header = {"schema": "carryscope-buybacks-v1", "run": {
            "id": run.id, "platform": run.platform, "day_utc": run.day_utc,
            "status": run.status, "summary": run.summary,
            "source_evidence": run.source_evidence, "event_ids": run.event_ids,
            "raw_evidence": run_raw.raw_evidence if run_raw is not None else None,
            "raw_evidence_sha256": run.raw_evidence_sha256,
            "raw_evidence_status": "AVAILABLE" if run_raw is not None else "PRUNED",
            "reason": run.reason, "recorded_at": _stamp(run.created_at),
        }}
        if path.exists():
            raise FileExistsError("archive already exists; verify the existing receipt")
        raw_file = path.open("xb")
        try:
            with raw_file as raw, gzip.GzipFile(
                filename="", fileobj=raw, mode="wb", mtime=0,
            ) as compressed:
                compressed.write((json.dumps(header, sort_keys=True) + "\n").encode())
                for key in run.event_ids:
                    event = session.get(BuybackExecution, key)
                    if event is None:
                        raise ValueError("capture references missing execution evidence")
                    evidence = session.get(BuybackExecutionRawEvidence, key)
                    if evidence is None:
                        raise ValueError(
                            "raw evidence is outside local retention; archive unavailable"
                        )
                    record = {"id": event.id, "normalized": event.normalized,
                              "raw_fill": evidence.raw_fill,
                              "raw_fill_sha256": event.raw_fill_sha256,
                              "provider_trade_id": event.provider_trade_id,
                              "provider_hash": event.provider_hash,
                              "recorded_at": _stamp(event.created_at)}
                    compressed.write((json.dumps(record, sort_keys=True) + "\n").encode())
            with path.open("rb") as source:
                sha256 = hashlib.file_digest(source, "sha256").hexdigest()
            result = verify_archive(path, sha256)
            with path.open("rb") as source:
                result["md5"] = hashlib.file_digest(source, "md5").hexdigest()
            result["path"] = str(path.resolve())
            result["day_utc"] = run.day_utc
            result["platform"] = run.platform
            result["cloud_verified"] = False
            path.with_suffix(".receipt.json").write_text(
                json.dumps(result, indent=2) + "\n", encoding="utf-8",
            )
            return result
        except Exception:
            path.unlink(missing_ok=True)
            raise
