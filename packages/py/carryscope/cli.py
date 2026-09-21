import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .collector import ALLOWED_JOBS, backfill_listing_events, run_job
from .config import Settings
from .enums import MappingStatus
from .mapping import apply_manual_review
from .olp_monitor import OLPIndexer, run_olp_job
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
    try:
        settings = Settings()
        if args.command == "collect":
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
