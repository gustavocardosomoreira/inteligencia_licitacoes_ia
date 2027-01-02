import json
from hashlib import sha256
from types import SimpleNamespace

from app.workspace_core.referential_sources import copy_legacy_sources


def test_copy_legacy_sources_verifies_hash_and_never_overwrites(tmp_path):
    legacy, persistent = tmp_path / "legacy", tmp_path / "persistent"
    (legacy / "w").mkdir(parents=True)
    (legacy / "w" / "good.pdf").write_bytes(b"good")
    (legacy / "w" / "conflict.pdf").write_bytes(b"original")
    (persistent / "w").mkdir(parents=True)
    (persistent / "w" / "conflict.pdf").write_bytes(b"other")
    receipt = SimpleNamespace(workspace_id="w", source_manifest_json=json.dumps([
        {"relative_path": "w/good.pdf", "sha256": sha256(b"good").hexdigest()},
        {"relative_path": "w/conflict.pdf", "sha256": sha256(b"original").hexdigest()},
        {"relative_path": "w/missing.pdf", "sha256": sha256(b"missing").hexdigest()},
        {"relative_path": "../other", "sha256": "bad"},
    ]))
    class Query:
        def all(self): return [receipt]
    class DB:
        def query(self, model): return Query()
    result = copy_legacy_sources(DB(), legacy_root=legacy, storage_root=persistent)
    assert result == {"copied": 1, "already_present": 0, "missing": 1, "invalid": 1, "conflict": 1}
    assert (persistent / "w" / "good.pdf").read_bytes() == b"good"
    assert (persistent / "w" / "conflict.pdf").read_bytes() == b"other"
