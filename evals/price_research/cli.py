"""Developer CLI for Price Research evaluation packets.

Examples (from repository root):

    python -m evals.price_research.cli validate path/to/packet.json
    python -m evals.price_research.cli replay path/to/packet.json
    python -m evals.price_research.cli semantic-case path/to/packet.json
    python -m evals.price_research.cli capture --workspace-id ... --case-id ... --run-id ...
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .packets import EvaluationPacket, PacketStore
from .replay import ReplayEvaluator
from .semantic import build_semantic_case


_REPO_ROOT = Path(__file__).resolve().parents[2]
_BACKEND_ROOT = _REPO_ROOT / "backend"


def _load_packet(path: str | Path) -> EvaluationPacket:
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    return EvaluationPacket.from_dict(raw)


def _ensure_backend_path() -> None:
    backend = str(_BACKEND_ROOT)
    if backend not in sys.path:
        sys.path.insert(0, backend)


def replay_packet(packet: EvaluationPacket) -> dict[str, Any]:
    """Run the frozen packet through the application's pure replay seam."""

    _ensure_backend_path()
    from app.price_research.evaluation_adapter import project_evaluation_packet

    return ReplayEvaluator(project_evaluation_packet).evaluate(packet).to_dict()


def capture_packet(
    *,
    workspace_id: str,
    case_id: str,
    run_id: str,
    conversation_id: str | None = None,
    turn_id: str | None = None,
    referential_revision: str | None = None,
    store_root: str | Path | None = None,
) -> Path:
    """Capture current app state once, validate it, then store append-only."""

    _ensure_backend_path()
    from app.db.session import SessionLocal
    from app.price_research.evaluation_export import capture_evaluation_packet_payload

    db = SessionLocal()
    try:
        payload = capture_evaluation_packet_payload(
            db,
            workspace_id=workspace_id,
            case_id=case_id,
            run_id=run_id,
            referential_revision=referential_revision,
            conversation_id=conversation_id,
            turn_id=turn_id,
        )
    finally:
        db.close()
    packet = EvaluationPacket.from_dict(payload)
    root = Path(store_root) if store_root is not None else Path(__file__).resolve().parent
    return PacketStore(root).save(packet)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Price Research evaluation harness")
    subparsers = parser.add_subparsers(dest="command", required=True)

    validate = subparsers.add_parser("validate", help="validate one immutable packet")
    validate.add_argument("packet")

    replay = subparsers.add_parser("replay", help="run deterministic replay checks")
    replay.add_argument("packet")

    semantic = subparsers.add_parser(
        "semantic-case", help="emit the semantic judge input for Codex/reviewer"
    )
    semantic.add_argument("packet")
    semantic.add_argument("--baseline")

    capture = subparsers.add_parser("capture", help="capture a live app snapshot read-only")
    capture.add_argument("--workspace-id", required=True)
    capture.add_argument("--case-id", required=True)
    capture.add_argument("--run-id", required=True)
    capture.add_argument("--conversation-id")
    capture.add_argument("--turn-id")
    capture.add_argument("--referential-revision")
    capture.add_argument("--store-root")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.command == "validate":
        packet = _load_packet(args.packet)
        print(json.dumps({"case_id": packet.case_id, "run_id": packet.run_id, "valid": True}))
        return 0
    if args.command == "replay":
        print(json.dumps(replay_packet(_load_packet(args.packet)), ensure_ascii=False, indent=2))
        return 0
    if args.command == "semantic-case":
        packet = _load_packet(args.packet)
        baseline = _load_packet(args.baseline) if args.baseline else None
        print(
            json.dumps(
                build_semantic_case(packet, baseline=baseline),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    if args.command == "capture":
        path = capture_packet(
            workspace_id=args.workspace_id,
            case_id=args.case_id,
            run_id=args.run_id,
            conversation_id=args.conversation_id,
            turn_id=args.turn_id,
            referential_revision=args.referential_revision,
            store_root=args.store_root,
        )
        print(path)
        return 0
    raise AssertionError(f"unknown command: {args.command}")


if __name__ == "__main__":  # pragma: no cover - exercised through python -m
    raise SystemExit(main())
