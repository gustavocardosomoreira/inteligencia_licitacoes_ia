#!/usr/bin/env python3
"""Dependency-light Python candidate for the hydration control plane."""

from __future__ import annotations

import argparse
import json
import sys
import time
from copy import deepcopy
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from app.hydration_selection import (  # noqa: E402
    CandidateSnapshot,
    ResourceSnapshot,
    select_workspace,
)


def snapshot(candidate):
    return CandidateSnapshot(
        workspace_id=candidate["WorkspaceID"],
        candidate_id=int(candidate["CandidateID"]),
        numero_controle_pncp=candidate["NCP"],
        position=int(candidate["Position"]),
        edital_search_summary_complete=bool(candidate.get("Rich")),
        resources={
            name: ResourceSnapshot(
                state=value["State"],
                attempted=bool(value.get("Attempted")),
            )
            for name, value in candidate["Resources"].items()
        },
    )


def workspace_selection(candidates, workspace_id, deferred, completed):
    return select_workspace(
        [
            snapshot(candidate)
            for candidate in candidates
            if candidate["WorkspaceID"] == workspace_id
        ],
        deferred=frozenset(deferred),
        completed=frozenset(completed),
    )


def drain_fixture(fixture):
    candidates = deepcopy(fixture["Candidates"])
    by_id = {int(candidate["CandidateID"]): candidate for candidate in candidates}
    active = fixture.get("ActiveWorkspace")
    focused_id = fixture.get("FocusedCandidateID")
    recency = list(fixture["WorkspaceRecencyOrder"])
    fail_once = {
        (int(item["CandidateID"]), item["Resource"])
        for item in fixture.get("FailOnce", [])
    }
    failed_once = set()
    trace = []
    session = 1

    while True:
        deferred = set()
        completed = set()
        yielded_focus = False
        session_had_failure = False
        while True:
            chosen = None
            focused = False
            if active and focused_id is not None and not yielded_focus:
                selection = select_workspace(
                    [snapshot(by_id[int(focused_id)])],
                    deferred=frozenset(deferred),
                    completed=frozenset(completed),
                )
                deferred.difference_update(selection.clear_deferred)
                if selection.decision is not None:
                    chosen = selection.decision
                    focused = True
            if chosen is None and active:
                selection = workspace_selection(
                    candidates, active, deferred, completed
                )
                deferred.difference_update(selection.clear_deferred)
                chosen = selection.decision
            if chosen is None:
                for workspace_id in recency:
                    if workspace_id == active:
                        continue
                    selection = workspace_selection(
                        candidates, workspace_id, deferred, completed
                    )
                    deferred.difference_update(selection.clear_deferred)
                    if selection.decision is not None:
                        chosen = selection.decision
                        break
            if chosen is None:
                break

            candidate = by_id[chosen.candidate_id]
            outcomes = []
            focused_failed = False
            for resource in chosen.resources:
                fail_key = (chosen.candidate_id, resource)
                state = candidate["Resources"][resource]
                state["Attempted"] = True
                if fail_key in fail_once and fail_key not in failed_once:
                    failed_once.add(fail_key)
                    state["State"] = "failed"
                    deferred.add(
                        (chosen.workspace_id, chosen.candidate_id, resource)
                    )
                    outcomes.append(resource + ":failed")
                    session_had_failure = True
                    focused_failed = True
                else:
                    state["State"] = "empty"
                    completed.add(
                        (chosen.workspace_id, chosen.candidate_id, resource)
                    )
                    outcomes.append(resource + ":empty")
            if focused and focused_failed:
                yielded_focus = True
            trace.append(
                [
                    session,
                    chosen.workspace_id,
                    chosen.candidate_id,
                    chosen.numero_controle_pncp,
                    chosen.track,
                    list(chosen.resources),
                    outcomes,
                ]
            )

        if not session_had_failure:
            break
        session += 1
        if session > 8:
            raise RuntimeError("unexpected retry loop")

    return trace


def generated_fixture(count):
    workspaces = [f"ws-{index:02d}" for index in range(30)]
    resource_template = {
        "metadata": {"State": "fresh", "Attempted": True},
        "items": {"State": "fresh", "Attempted": True},
        "contratacao_files": {"State": "empty", "Attempted": True},
        "ata_entities": {"State": "empty", "Attempted": True},
        "contrato_entities": {"State": "empty", "Attempted": True},
    }
    positions = {workspace: 0 for workspace in workspaces}
    candidates = []
    for index in range(count):
        workspace = workspaces[index % len(workspaces)]
        candidates.append(
            {
                "WorkspaceID": workspace,
                "CandidateID": index + 1,
                "NCP": f"ncp-{index + 1}",
                "Position": positions[workspace],
                "Rich": False,
                "Resources": deepcopy(resource_template),
            }
        )
        positions[workspace] += 1
    return {
        "ActiveWorkspace": workspaces[0] if candidates else "",
        "FocusedCandidateID": None,
        "WorkspaceRecencyOrder": workspaces,
        "FailOnce": [],
        "Candidates": candidates,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--corpus",
        type=Path,
        default=Path(__file__).with_name("corpus.json"),
    )
    parser.add_argument("--generate", type=int, default=0)
    parser.add_argument("--hold-seconds", type=float, default=0.0)
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()
    fixture = (
        generated_fixture(args.generate)
        if args.generate
        else json.loads(args.corpus.read_text(encoding="utf-8"))
    )
    trace = drain_fixture(fixture)
    if not args.quiet:
        print(json.dumps(trace, ensure_ascii=False, separators=(",", ":")))
    if args.hold_seconds > 0:
        time.sleep(args.hold_seconds)


if __name__ == "__main__":
    main()
