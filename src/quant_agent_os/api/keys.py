"""API keys with scopes (decision 0011): generated once, stored only as SHA-256 hashes.

A keys file is TOML with one ``[[keys]]`` table per key::

    [[keys]]
    principal = "alice"
    sha256 = "<64 hex characters>"
    scopes = ["tools:list", "tools:call"]
    expires = 2027-01-31T00:00:00Z  # optional
    groups = ["growth-desk"]        # optional; what an access policy reads (decision 0021)
    created = 2026-12-24T00:00:00Z  # optional; set on new keys
    disabled = true                 # optional; set by `qaos keys revoke`, with the two below
    disabled_at = 2026-12-25T00:00:00Z
    disabled_reason = "left the firm"

Keys are 32 random bytes, so a plain SHA-256 is enough to store them; nothing here needs the
``api`` extra. Revocation keeps the entry, disabled, so the audit log (``api-keys.audit.jsonl``
beside the keys file) keeps meaning.
"""

from __future__ import annotations

import contextlib
import getpass
import hashlib
import hmac
import json
import logging
import os
import secrets
import tempfile
import threading
import tomllib
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal, get_args

from pydantic import AwareDatetime, BaseModel, Field, ValidationError, model_validator

from quant_agent_os.tenancy import DEFAULT_TENANT, TENANT_ID

Scope = Literal["tools:list", "tools:call", "runs:read", "runs:approve"]
SCOPES: tuple[Scope, ...] = get_args(Scope)
KEY_PREFIX = "qaos_"
KEY_ID_LENGTH = 12
AUDIT_FILE = "api-keys.audit.jsonl"
KeyStatus = Literal["active", "expired", "disabled"]
logger = logging.getLogger("quant_agent_os.api")
PRINCIPAL_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._@-]{0,63}$"


class ApiKeyError(ValueError):
    """Raised when a keys file is missing or invalid, or a key cannot be added."""


class ApiKey(BaseModel):
    """One key's hash, who it belongs to, its tenant (decision 0013), and what it may do."""

    principal: str = Field(pattern=PRINCIPAL_PATTERN)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    scopes: frozenset[Scope] = Field(min_length=1)
    tenant: str = Field(default=DEFAULT_TENANT, pattern=TENANT_ID.pattern)
    disabled: bool = False
    expires: AwareDatetime | None = None
    groups: frozenset[Annotated[str, Field(pattern=PRINCIPAL_PATTERN)]] = frozenset()
    created: AwareDatetime | None = None  # None for keys issued before 1.2.0
    disabled_at: AwareDatetime | None = None
    disabled_reason: str | None = Field(default=None, min_length=1)

    @property
    def expired(self) -> bool:
        """Return whether the key's expiry has passed."""
        return self.expires is not None and self.expires <= datetime.now(UTC)

    @property
    def id(self) -> str:
        """Return the id, the first characters of the hash: it names a key without revealing it."""
        return self.sha256[:KEY_ID_LENGTH]

    @property
    def status(self) -> KeyStatus:
        """Return whether the key is active, expired, or disabled (disabled wins)."""
        if self.disabled:
            return "disabled"
        return "expired" if self.expired else "active"

    @model_validator(mode="after")
    def _approvers_cannot_call(self) -> ApiKey:
        if {"runs:approve", "tools:call"} <= self.scopes:
            raise ValueError(
                "a key with runs:approve cannot also have tools:call: the key an agent's client "
                "holds must never be able to approve (decision 0014)"
            )
        return self


class _KeyFile(BaseModel):
    keys: list[ApiKey] = Field(default_factory=list)


def new_key() -> str:
    """Return a new random API key."""
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_key(key: str) -> str:
    """Return the SHA-256 (hex) under which ``key`` is stored."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def load_keys(path: Path) -> list[ApiKey]:
    """Read a keys file; raise `ApiKeyError` naming the problem."""
    try:
        data = tomllib.loads(path.read_text("utf-8"))
        keys = _KeyFile.model_validate(data).keys
    except FileNotFoundError as error:
        raise ApiKeyError(
            f"No API keys file at {path}; create one with `qaos keys new`."
        ) from error
    except ValidationError as error:  # its plain text repeats the input, which holds key hashes
        problems = "; ".join(
            f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in error.errors()
        )
        raise ApiKeyError(f"Invalid API keys file {path}: {problems}") from error
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise ApiKeyError(f"Invalid API keys file {path}: {error}") from error
    hashes = [key.sha256 for key in keys]
    if len(set(hashes)) != len(hashes):
        raise ApiKeyError(f"Invalid API keys file {path}: a key hash appears twice.")
    return keys


def add_key(
    path: Path,
    principal: str,
    scopes: Iterable[Scope],
    *,
    tenant: str = DEFAULT_TENANT,
    expires: datetime | None = None,
    groups: Iterable[str] = (),
) -> str:
    """Generate a key, append its hash to ``path`` (created with mode 0600), and return it.

    The key itself is returned once and never written anywhere. A key acts only within its
    ``tenant``, and until ``expires`` if given. ``groups`` are what an access policy reads.
    """
    key = new_key()
    try:
        entry = ApiKey(
            principal=principal,
            sha256=hash_key(key),
            scopes=frozenset(scopes),
            tenant=tenant,
            expires=expires,
            groups=frozenset(groups),
            created=datetime.now(UTC),
        )
    except ValidationError as error:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc']) or 'key'}: {item['msg']}"
            for item in error.errors()
        )
        raise ApiKeyError(f"Cannot add the key: {problems}") from error
    if path.exists():
        load_keys(path)  # refuse to append to a file the server could not read
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
        handle.write("\n" + _key_block(entry))
    # The key is stored now; an audit failure must not hide it from the operator, so it is logged.
    try:
        _audit(path, "new", entry)
    except ApiKeyError as error:
        logger.error("The key %s was added, but: %s", entry.id, error)
    return key


def key_by_id(path: Path, identifier: str) -> ApiKey:
    """Return the one key in ``path`` whose id is ``identifier``; raise `ApiKeyError` otherwise."""
    matches = [key for key in load_keys(path) if key.id == identifier]
    if not matches:
        raise ApiKeyError(f"No key in {path} has id {identifier}; `qaos keys list` shows the ids.")
    if len(matches) > 1:
        raise ApiKeyError(
            f"Id {identifier} matches {len(matches)} keys in {path}; nothing changed."
        )
    return matches[0]


def revoke_key(path: Path, identifier: str, reason: str) -> ApiKey:
    """Disable the key whose id is ``identifier`` in ``path``, record why, and return it.

    The entry stays in the file, disabled. The file is replaced atomically with mode 0600, so a
    running `KeyRing` refuses the key at its next request. An unknown, ambiguous, or already
    disabled id raises `ApiKeyError` and changes nothing.
    """
    reason = reason.strip()
    if not reason or "\n" in reason:
        raise ApiKeyError("A revocation needs a reason on one line (--reason).")
    entries = load_keys(path)
    target = key_by_id(path, identifier)
    if target.disabled:
        raise ApiKeyError(f"Key {identifier} is already disabled; nothing changed.")
    revoked = target.model_copy(
        update={"disabled": True, "disabled_at": datetime.now(UTC), "disabled_reason": reason}
    )
    entries = [revoked if entry.sha256 == target.sha256 else entry for entry in entries]
    _replace_keys_file(path, "".join("\n" + _key_block(entry) for entry in entries))
    _audit(path, "revoke", revoked, reason)
    return revoked


def _key_block(entry: ApiKey) -> str:
    """Return the TOML table for ``entry``; every string is JSON-escaped, which TOML also reads."""

    def text(value: str) -> str:
        return json.dumps(value, ensure_ascii=False)

    lines = [
        "[[keys]]",
        f"principal = {text(entry.principal)}",
        f"sha256 = {text(entry.sha256)}",
        f"scopes = [{', '.join(text(scope) for scope in sorted(entry.scopes))}]",
    ]
    if entry.tenant != DEFAULT_TENANT:
        lines.append(f"tenant = {text(entry.tenant)}")
    if entry.expires:
        lines.append(f"expires = {entry.expires.isoformat()}")
    if entry.groups:
        lines.append(f"groups = [{', '.join(text(group) for group in sorted(entry.groups))}]")
    if entry.created:
        lines.append(f"created = {entry.created.isoformat()}")
    if entry.disabled:
        lines.append("disabled = true")
    if entry.disabled_at:
        lines.append(f"disabled_at = {entry.disabled_at.isoformat()}")
    if entry.disabled_reason:
        lines.append(f"disabled_reason = {text(entry.disabled_reason)}")
    return "\n".join(lines) + "\n"


def _replace_keys_file(path: Path, text: str) -> None:
    """Replace ``path`` atomically: write a 0600 file beside it, then rename it over ``path``."""
    descriptor, temporary = tempfile.mkstemp(
        dir=path.parent, prefix=f".{path.name}.", suffix=".tmp"
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(temporary)
        raise


def _audit(path: Path, action: str, entry: ApiKey, reason: str | None = None) -> None:
    """Append one line to the audit log beside ``path``: what changed, to which key, by whom."""
    line = {
        "time": datetime.now(UTC).isoformat(),
        "action": action,
        "key_id": entry.id,
        "principal": entry.principal,
        "operator": _operator(),
        "reason": reason,
    }
    audit = path.parent / AUDIT_FILE
    try:
        descriptor = os.open(audit, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(descriptor, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(line, sort_keys=True) + "\n")
    except OSError as error:
        raise ApiKeyError(f"could not write the audit log {audit}: {error}") from error


def _operator() -> str:
    """Return the OS user who ran the command, for the audit log."""
    try:
        return getpass.getuser()
    except (OSError, KeyError):
        return "unknown"


class KeyRing:
    """The keys a server accepts: enabled ones whose expiry has not passed.

    `from_file` follows a keys file, so issuing or revoking a key needs no restart. If the file
    becomes missing or invalid, no key is accepted until it is fixed: a mistyped revocation must
    not leave the revoked key working.
    """

    def __init__(self, keys: Iterable[ApiKey]) -> None:
        self._keys = [key for key in keys if not key.disabled]
        self._path: Path | None = None
        self._stamp: tuple[int, int, int] | None = None
        self._lock = threading.Lock()

    @classmethod
    def from_file(cls, path: Path, *, missing_ok: bool = False) -> KeyRing:
        """Return a ring that follows ``path``; raise `ApiKeyError` if it cannot be read now.

        With ``missing_ok``, a missing file is an empty ring that starts following the file
        once it is created (a server with sign-in needs no key).
        """
        stamp = _stamp_of(path)  # first, so a change made while loading is seen next time
        ring = cls([] if missing_ok and stamp is None else load_keys(path))
        ring._path = path
        ring._stamp = stamp
        return ring

    def __len__(self) -> int:
        self._reload()
        return sum(not key.expired for key in self._keys)

    def enabled(self) -> tuple[ApiKey, ...]:
        """Return the enabled keys as the ring holds them now; never re-raises a read error."""
        self._reload()
        return tuple(self._keys)

    def authenticate(self, presented: str) -> ApiKey | None:
        """Return the key matching ``presented``, comparing every hash in constant time."""
        self._reload()
        digest = hash_key(presented)
        found: ApiKey | None = None
        for key in self._keys:
            if hmac.compare_digest(key.sha256, digest):
                found = key
        return None if found is None or found.expired else found

    def _reload(self) -> None:
        """Re-read the file if it changed; only a change costs more than one `stat`."""
        if self._path is None:
            return
        with self._lock:
            stamp = _stamp_of(self._path)
            if stamp == self._stamp:
                return
            self._stamp = stamp
            try:
                self._keys = [key for key in load_keys(self._path) if not key.disabled]
            except ApiKeyError as error:
                self._keys = []
                logger.error("Accepting no API keys until this is fixed: %s", error)


def _stamp_of(path: Path) -> tuple[int, int, int] | None:
    """Return what identifies a version of ``path``: inode, size, and modification time."""
    try:
        info = path.stat()
    except OSError:
        return None
    return info.st_ino, info.st_size, info.st_mtime_ns
