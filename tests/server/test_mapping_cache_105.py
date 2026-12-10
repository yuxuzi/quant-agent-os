"""1.0.5 patch: the mapping cache lock is not held while a table is read."""

import threading
from types import SimpleNamespace

from quant_platform._mapping import MappedDatasetStore


def test_a_cached_table_returns_while_another_table_is_being_read(
    monkeypatch: object,
) -> None:
    store = MappedDatasetStore(SimpleNamespace(parts=()), ttl_seconds=600.0)  # type: ignore[arg-type]
    started = threading.Event()
    release = threading.Event()

    def read_table(name: str) -> tuple[dict[str, list[float]], list[object], list[str]]:
        if name == "slow":
            started.set()
            release.wait(10)
        return {"value": [1.0]}, [], []  # type: ignore[return-value]

    monkeypatch.setattr(store, "_read_table", read_table)  # type: ignore[attr-defined]
    store._load("fast", fresh=False)  # cache "fast" first, unblocked

    slow = threading.Thread(target=store._load, args=("slow",), kwargs={"fresh": False})
    slow.start()
    assert started.wait(5)
    result: list[object] = []
    fast = threading.Thread(target=lambda: result.append(store._load("fast", fresh=False)))
    fast.start()
    fast.join(timeout=5)
    try:
        assert not fast.is_alive(), "the cached table waited for the other table's read"
        assert result and result[0][0] == {"value": [1.0]}  # type: ignore[index]
    finally:
        release.set()
        slow.join(timeout=5)
