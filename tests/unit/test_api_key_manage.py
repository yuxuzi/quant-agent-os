"""`qaos keys list` and `qaos keys revoke` (BA-59): ids, statuses, revocation, and the audit log."""

import json
import os
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from typer.testing import CliRunner

from quant_agent_os.api import ApiKeyError, KeyRing, add_key, hash_key, load_keys
from quant_agent_os.api.keys import AUDIT_FILE, revoke_key
from quant_platform.cli import app


def _key_id(key: str) -> str:
    return hash_key(key)[:12]


def _audit(path: Path) -> list[dict[str, object]]:
    audit = path.parent / AUDIT_FILE
    return [json.loads(line) for line in audit.read_text("utf-8").splitlines()]


def test_list_shows_ids_and_statuses_but_never_key_material(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    key = add_key(path, "alice", ["tools:list"], groups=["risk"])
    add_key(path, "bob", ["runs:read"], expires=datetime.now(UTC) - timedelta(days=1))

    result = CliRunner().invoke(app, ["keys", "list", "--keys", str(path)])

    assert result.exit_code == 0, result.output
    assert _key_id(key) in result.stdout and "alice" in result.stdout and "risk" in result.stdout
    assert "active" in result.stdout and "expired" in result.stdout
    assert key not in result.stdout and hash_key(key) not in result.stdout
    assert "qaos_" not in result.stdout


def test_list_hides_disabled_keys_unless_asked(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    key = add_key(path, "alice", ["tools:list"])
    revoke_key(path, _key_id(key), "gone")
    runner = CliRunner()

    default = runner.invoke(app, ["keys", "list", "--keys", str(path)])
    everything = runner.invoke(app, ["keys", "list", "--all", "--keys", str(path)])

    assert _key_id(key) not in default.stdout and "--all" in default.stdout
    assert _key_id(key) in everything.stdout and "disabled" in everything.stdout


def test_an_old_keys_file_without_created_lists_cleanly(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    key = "old-key"
    path.write_text(
        f'[[keys]]\nprincipal = "alice"\nsha256 = "{hash_key(key)}"\nscopes = ["tools:list"]\n',
        "utf-8",
    )

    result = CliRunner().invoke(app, ["keys", "list", "--keys", str(path)])

    assert result.exit_code == 0, result.output
    assert _key_id(key) in result.stdout and "unknown" in result.stdout


def test_a_file_with_unknown_fields_still_loads(tmp_path: Path) -> None:
    # An older binary reads a newer file: fields it does not know are ignored (BA-59).
    path = tmp_path / "keys.toml"
    key = add_key(path, "alice", ["tools:list"])
    path.write_text(path.read_text("utf-8") + "future_field = 1\n", "utf-8")

    (stored,) = load_keys(path)

    assert stored.sha256 == hash_key(key)


def test_revoke_disables_exactly_one_key_and_a_running_ring_refuses_it(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    alice = add_key(path, "alice", ["tools:list"])
    bob = add_key(path, "bob", ["tools:list"])
    ring = KeyRing.from_file(path)
    assert ring.authenticate(alice) is not None

    result = CliRunner().invoke(
        app, ["keys", "revoke", _key_id(alice), "--reason", "left the firm", "--keys", str(path)]
    )

    assert result.exit_code == 0, result.output
    assert ring.authenticate(alice) is None  # at its next request
    assert ring.authenticate(bob) is not None
    by_principal = {key.principal: key for key in load_keys(path)}
    assert by_principal["alice"].disabled and by_principal["alice"].disabled_at is not None
    assert by_principal["alice"].disabled_reason == "left the firm"
    assert not by_principal["bob"].disabled
    assert hash_key(alice) in path.read_text("utf-8")  # the entry stays


def test_an_ambiguous_id_is_refused_and_nothing_changes(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    first = hash_key("first")
    second = first[:12] + "0" * 52  # the same 12-character id, a different key
    path.write_text(
        f'[[keys]]\nprincipal = "a"\nsha256 = "{first}"\nscopes = ["tools:list"]\n\n'
        f'[[keys]]\nprincipal = "b"\nsha256 = "{second}"\nscopes = ["tools:list"]\n',
        "utf-8",
    )
    before = path.read_bytes()

    with pytest.raises(ApiKeyError, match="matches 2 keys"):
        revoke_key(path, first[:12], "x")

    assert path.read_bytes() == before
    assert not (tmp_path / AUDIT_FILE).exists()


def test_an_unknown_id_is_refused_and_nothing_changes(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    add_key(path, "alice", ["tools:list"])
    before = path.read_bytes()

    result = CliRunner().invoke(
        app, ["keys", "revoke", "zzzzzzzzzzzz", "--reason", "x", "--keys", str(path)]
    )

    assert result.exit_code == 1 and "No key" in result.stderr
    assert path.read_bytes() == before


def test_a_revocation_needs_a_reason_and_only_happens_once(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    key = add_key(path, "alice", ["tools:list"])
    runner = CliRunner()

    missing = runner.invoke(app, ["keys", "revoke", _key_id(key), "--keys", str(path)])
    blank = runner.invoke(
        app, ["keys", "revoke", _key_id(key), "--reason", "  ", "--keys", str(path)]
    )
    revoke_key(path, _key_id(key), "first")
    again = runner.invoke(
        app, ["keys", "revoke", _key_id(key), "--reason", "second", "--keys", str(path)]
    )

    assert missing.exit_code == 2
    assert blank.exit_code == 1 and "reason" in blank.stderr
    assert again.exit_code == 1 and "already disabled" in again.stderr
    assert load_keys(path)[0].disabled_reason == "first"


def test_the_file_stays_private_and_is_replaced_not_rewritten(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    key = add_key(path, "alice", ["tools:list"])
    add_key(path, "bob", ["tools:list"])
    inode_before = path.stat().st_ino

    revoke_key(path, _key_id(key), "gone")

    assert path.stat().st_ino != inode_before
    if os.name == "posix":  # Windows has no POSIX file modes
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert not [item for item in tmp_path.iterdir() if item.name.endswith(".tmp")]


def test_a_failed_write_leaves_the_file_as_it_was(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "keys.toml"
    key = add_key(path, "alice", ["tools:list"])
    before = path.read_bytes()

    def broken_replace(source: str, target: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken_replace)
    with pytest.raises(OSError):
        revoke_key(path, _key_id(key), "gone")

    assert path.read_bytes() == before
    assert not [item for item in tmp_path.iterdir() if item.name.endswith(".tmp")]


def test_the_audit_log_gets_one_line_per_new_key_and_revocation(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    alice = add_key(path, "alice", ["tools:list"])
    add_key(path, "bob", ["tools:list"])
    revoke_key(path, _key_id(alice), "left the firm")

    lines = _audit(path)

    assert [line["action"] for line in lines] == ["new", "new", "revoke"]
    assert lines[2]["key_id"] == _key_id(alice)
    assert lines[2]["principal"] == "alice"
    assert lines[2]["reason"] == "left the firm"
    assert lines[0]["reason"] is None
    assert all(isinstance(line["operator"], str) and line["operator"] for line in lines)
    assert all(isinstance(line["time"], str) for line in lines)
    text = (tmp_path / AUDIT_FILE).read_text("utf-8")
    assert alice not in text and hash_key(alice) not in text
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / AUDIT_FILE).stat().st_mode) == 0o600


def test_a_new_entry_records_when_it_was_created(tmp_path: Path) -> None:
    path = tmp_path / "keys.toml"
    before = datetime.now(UTC)

    add_key(path, "alice", ["tools:list"])

    (stored,) = load_keys(path)
    assert stored.created is not None and stored.created >= before
