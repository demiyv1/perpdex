import json
import sys

from carryscope.config import Settings
from carryscope.long_hold_engine import EXPERIMENT_JOBS, run_experiment_job

ALLOWED_JOBS = {
    "rolling-create",
    "cohort-state",
    "maturity",
    *EXPERIMENT_JOBS,
}


def main() -> None:
    settings = Settings()
    job = sys.argv[1] if len(sys.argv) > 1 else "status"
    if job != "status" and job not in ALLOWED_JOBS:
        raise SystemExit(f"unknown research job: {job}")
    if job in EXPERIMENT_JOBS:
        print(json.dumps(run_experiment_job(settings, job), ensure_ascii=False))
        return
    is_experiment = False
    status = (
        "FIXTURE_ONLY"
        if settings.data_mode == "fixture"
        else ("WAITING_VARIATIONAL_RATE_SOURCE" if is_experiment else "PENDING_LIVE_VALIDATION")
    )
    print(
        json.dumps(
            {
                "service": "research",
                "job": job,
                "status": status,
                "calculation_version": "long-hold-v1" if is_experiment else "fixture-v1",
                "writes": 0,
                "reason": (
                    "fixture jobs do not create production cohorts"
                    if settings.data_mode == "fixture"
                    else (
                        "four-leg writes remain blocked until rate, mapping, fee, market and execution evidence validate"
                        if is_experiment
                        else "live calculation requires validated persisted inputs"
                    )
                ),
            }
        )
    )


if __name__ == "__main__":
    main()
