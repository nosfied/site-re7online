#!/usr/bin/env python3
"""Regression cases for deployment evidence and complementary retention closure."""

from __future__ import annotations

import importlib.util
import copy
import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = importlib.util.spec_from_file_location(
    "verify_deployment_record", HERE / "verify-deployment-record.py"
)
assert SPEC and SPEC.loader
validator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validator)


def expect_pass(observed: dict, label: str) -> None:
    validator.verify_socket_owner(observed, label)


def expect_deny(observed: dict, label: str) -> None:
    try:
        validator.verify_socket_owner(observed, label)
    except SystemExit as exc:
        if "DEPLOYMENT_RECORD_INVALID" not in str(exc):
            raise
    else:
        raise AssertionError(f"{label} unexpectedly passed")


expect_pass({
    "pid": 4100,
    "socketOwnerPid": 4100,
    "socketOwnerRelation": "DIRECT",
    "socketOwnerChain": [4100],
}, "DIRECT")

expect_pass({
    "pid": 4200,
    "socketOwnerPid": 4202,
    "socketOwnerRelation": "DESCENDANT",
    "socketOwnerChain": [4202, 4201, 4200],
}, "DESCENDANT")

expect_deny({
    "pid": 4300,
    "socketOwnerPid": 4302,
    "socketOwnerRelation": "DESCENDANT",
    "socketOwnerChain": [4301, 4300],
}, "INVALID_CHAIN")

# A daemon-owned socket does not terminate at the PM2 application PID and is denied.
expect_deny({
    "pid": 4400,
    "socketOwnerPid": 99,
    "socketOwnerRelation": "DIRECT",
    "socketOwnerChain": [99],
}, "PM2_DAEMON_OWNER")


def run_api_worker_fixture(mutator=None, expect_failure=False) -> None:
    original_root = validator.ROOT
    original_argv = sys.argv
    source_state = json.loads(
        (original_root / "docs/saas/CURRENT_STATE.json").read_text(encoding="utf-8")
    )
    record_relative = source_state["activeDeploymentRecord"]
    source_record = json.loads(
        (original_root / record_relative).read_text(encoding="utf-8")
    )
    state = copy.deepcopy(source_state)
    record = copy.deepcopy(source_record)
    if mutator:
        mutator(state, record)
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        record_path = root / record_relative
        record_path.parent.mkdir(parents=True)
        record_path.write_text(json.dumps(record), encoding="utf-8")
        state_path = root / "docs/saas/CURRENT_STATE.json"
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state), encoding="utf-8")
        validator.ROOT = root
        sys.argv = ["verify-deployment-record.py"]
        try:
            validator.main()
        except SystemExit as exc:
            if not expect_failure or "DEPLOYMENT_RECORD_INVALID" not in str(exc):
                raise
        else:
            if expect_failure:
                raise AssertionError("tampered complementary closure unexpectedly passed")
        finally:
            validator.ROOT = original_root
            sys.argv = original_argv


run_api_worker_fixture()
run_api_worker_fixture(
    lambda state, record: record["builderRetentionClosure"].update(
        {"terminalReceiptSha256": "0" * 64}
    ),
    expect_failure=True,
)
run_api_worker_fixture(
    lambda state, record: state["production"]["lastFinalization"].update(
        {"externalBuilderDebt": True}
    ),
    expect_failure=True,
)
run_api_worker_fixture(
    lambda state, record: record["administrativeClosure"][
        "successorWrapperControlPlane"
    ].update({"worktreeAbsent": False}),
    expect_failure=True,
)
run_api_worker_fixture(
    lambda state, record: state["apiOnly23df6798Active20261221"][
        "immediateRollbackReleases"
    ].pop("frontend"),
    expect_failure=True,
)
run_api_worker_fixture(
    lambda state, record: state["apiOnly23df6798Active20261221"].update({
        "promotionImmediateRollbackProjection": {
            "api": "immutable-b6b1935e-external-20261217T134417Z",
            "worker": "immutable-ca636cc1-external-20261216T010236Z",
        }
    }),
    expect_failure=True,
)
run_api_worker_fixture(
    lambda state, record: state["apiOnly12a12fa1Active20261223"][
        "immediateRollbackReleases"
    ].pop("frontend"),
    expect_failure=True,
)
run_api_worker_fixture(
    lambda state, record: state.update({
        "currentSelectionAuthorityKey": "apiOnly23df6798Active20261221",
        "currentProductionSelection": "API_23DF6798_FRONTEND_4E565C5B_WORKER_B6B1935E",
    }),
    expect_failure=True,
)

print("DEPLOYMENT_EVIDENCE_OK: socket relations and complementary closure tamper cases verified")
