import argparse
import json
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

from sqlalchemy import create_engine

from .buyback_archive import export_archive, verify_archive
from .buyback_aster import collect_aster
from .buyback_lighter import watch_lighter
from .buyback_lighter_defillama import collect_lighter_defillama
from .buyback_store import collect_buybacks, prune_buyback_raw_evidence
from .collector import ALLOWED_JOBS, backfill_listing_events, run_job
from .config import Settings
from .enums import MappingStatus
from .mapping import apply_manual_review
from .olp_monitor import OLPIndexer, run_olp_job
from .olp_retention import prune_olp_core_events
from .protocol_volume import collect_protocol_volumes
from .providers import (
    VariationalPublicProvider,
    classify_variational_instrument,
    variational_validation_report,
)
from .reconciliation import checks_from_manifest, evaluate_f1_gate
from .swap_schedule_docs import (
    VariationalSwapDocumentProvider,
    swap_document_validation_report,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="carryscope")
    subparsers = parser.add_subparsers(dest="command", required=True)
    buybacks = subparsers.add_parser("buybacks", help="persist one closed UTC day of buyback evidence")
    buybacks.add_argument("--day", type=date.fromisoformat, help="YYYY-MM-DD; defaults to yesterday UTC")
    buybacks.add_argument(
        "--platform", choices=["hyperliquid", "aster", "lighter"], default="hyperliquid"
    )
    daily_capture = subparsers.add_parser("value-capture-daily", help="capture supported platforms independently")
    daily_capture.add_argument("--day", type=date.fromisoformat)
    subparsers.add_parser(
        "lighter-buyback-watch",
        help="continuously sample the public Lighter L2 trade ledger with bounded storage",
    )
    archive = subparsers.add_parser("archive-buybacks", help="export a capture without deleting data")
    archive.add_argument("run_id")
    archive.add_argument("--directory", type=Path, default=Path("local-data/archives"))
    verify = subparsers.add_parser("verify-buyback-archive", help="verify a downloaded evidence archive")
    verify.add_argument("path", type=Path)
    verify.add_argument("--sha256", required=True)
    subparsers.add_parser(
        "prune-buyback-raw",
        help="prune expired raw evidence and value-capture rows outside the rolling window",
    )
    subparsers.add_parser(
        "prune-olp-core-events",
        help="retain only the configured newest OLP core-ledger event rows",
    )
    collector = subparsers.add_parser("collect", help="run one idempotent collector job")
    collector.add_argument("job", choices=sorted(ALLOWED_JOBS))
    collector.add_argument("--persist", action="store_true")
    collector.add_argument("--scheduled-at", help="UTC ISO-8601 scheduler identity")
    subparsers.add_parser(
        "listing-backfill",
        help="seed listing-monitor milestones from retained production evidence",
    )
    subparsers.add_parser("validate-production", help="validate production startup guards")
    olp = subparsers.add_parser("olp", help="run one OLP monitor P0 job")
    olp.add_argument("job", choices=sorted(OLPIndexer.JOBS))
    variational = subparsers.add_parser(
        "validate-variational-live", help="validate the official public market endpoint"
    )
    variational.add_argument("--output", type=Path)
    f1 = subparsers.add_parser("validate-f1", help="evaluate the Phase F1 hard gate")
    f1.add_argument("manifest", type=Path)
    mapping = subparsers.add_parser("mapping-review", help="write an audited manual decision")
    mapping.add_argument("mapping_id")
    mapping.add_argument("--decision", required=True, choices=["MANUAL_VERIFIED", "NEEDS_REVIEW"])
    mapping.add_argument("--operator", required=True)
    mapping.add_argument("--reason", required=True)
    return parser


def main() -> None:
    args = build_parser().parse_args()
    result: dict[str, Any]
    try:
        settings = Settings()
        if args.command == "value-capture-daily":
            day = args.day or (datetime.now(UTC).date() - timedelta(days=1))
            outcomes: dict[str, dict[str, Any]] = {}
            collectors: list[tuple[str, Callable[[Settings, date], dict[str, Any]]]] = [
                ("hyperliquid", collect_buybacks),
                ("aster", collect_aster),
                ("lighter", collect_lighter_defillama),
            ]
            for platform, collect in collectors:
                try:
                    outcomes[platform] = collect(settings, day)
                except Exception as error:
                    outcomes[platform] = {"status": "FAILED", "reason": type(error).__name__}
            try:
                volumes = collect_protocol_volumes(settings, day)["platforms"]
            except Exception as error:
                volumes = {"all": {"status": "FAILED", "reason": type(error).__name__}}
            result = {"day": day.isoformat(), "platforms": outcomes, "volumes": volumes}
        elif args.command == "archive-buybacks":
            engine = create_engine(settings.database_url)
            try:
                result = export_archive(engine, args.run_id, args.directory)
            finally:
                engine.dispose()
        elif args.command == "verify-buyback-archive":
            result = verify_archive(args.path, args.sha256)
        elif args.command == "prune-buyback-raw":
            result = prune_buyback_raw_evidence(settings)
        elif args.command == "prune-olp-core-events":
            result = prune_olp_core_events(settings)
        elif args.command == "lighter-buyback-watch":
            watch_lighter(settings)
            result = {"status": "STOPPED"}
        elif args.command == "buybacks":
            day = args.day or (datetime.now(UTC).date() - timedelta(days=1))
            if args.platform == "aster":
                result = collect_aster(settings, day)
            elif args.platform == "lighter":
                result = collect_lighter_defillama(settings, day)
            else:
                result = collect_buybacks(settings, day)
        elif args.command == "collect":
            scheduled_at = datetime.fromisoformat(args.scheduled_at) if args.scheduled_at else None
            result = run_job(settings, args.job, scheduled_at=scheduled_at, persist=args.persist)
        elif args.command == "listing-backfill":
            result = backfill_listing_events(settings)
        elif args.command == "validate-production":
            if settings.app_env != "production":
                result = {"status": "BLOCKED", "reason": "APP_ENV is not production"}
            else:
                result = {
                    "status": "PENDING_VALIDATION",
                    "reason": "Configuration guard passed; live E2E evidence still required",
                }
        elif args.command == "validate-variational-live":
            provider = VariationalPublicProvider(settings)
            snapshot = provider.snapshot(force=True)
            result = variational_validation_report(
                snapshot, settings.effective_variational_stats_api_base
            )
            swaps = [
                (item.ticker, classify_variational_instrument(item.name)[0])
                for item in snapshot.stats.listings
                if classify_variational_instrument(item.name)[0] == "SWAP"
            ]
            result["official_schedule_document"] = swap_document_validation_report(
                swaps,
                VariationalSwapDocumentProvider(
                    connect_timeout=settings.variational_doc_connect_timeout_seconds,
                    read_timeout=settings.variational_doc_read_timeout_seconds,
                ).fetch(),
            )
            if args.output:
                args.output.write_text(
                    json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8",
                )
        elif args.command == "olp":
            result = run_olp_job(settings, args.job)
            if args.job in {"pool-created", "protocol-events"}:
                result["retention"] = prune_olp_core_events(settings)
        elif args.command == "validate-f1":
            document = json.loads(args.manifest.read_text(encoding="utf-8"))
            gate = evaluate_f1_gate(checks_from_manifest(document))
            result = {
                "status": "PASS" if gate.allowed_to_enter_phase_g else "BLOCKED",
                "allowed_to_enter_phase_g": gate.allowed_to_enter_phase_g,
                "reasons": gate.reasons,
            }
        else:
            result = apply_manual_review(
                settings,
                args.mapping_id,
                MappingStatus(args.decision),
                args.operator,
                args.reason,
            )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if args.command == "value-capture-daily":
            platform_results = cast(dict[str, dict[str, Any]], result["platforms"])
            volume_results = cast(dict[str, dict[str, Any]], result["volumes"])
            if any(
                value["status"] in {"FAILED", "LOCKED"}
                for value in platform_results.values()
            ):
                raise SystemExit(1)
            if any(value["status"] == "FAILED" for value in volume_results.values()):
                raise SystemExit(1)
        if args.command == "validate-f1" and not result["allowed_to_enter_phase_g"]:
            raise SystemExit(2)
    except Exception as error:
        print(
            json.dumps({"status": "FAILED", "error": str(error)}, ensure_ascii=False),
            file=sys.stderr,
        )
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
