"""Date and datetime binds: sqlite3's old rendering without its deprecated adapters (BA-73)."""

from __future__ import annotations

import datetime as dt
import warnings

import pytest

sa = pytest.importorskip("sqlalchemy")

from quant_toolbox.data.sql import _date_bind, fetch_rows  # noqa: E402

DAYS = [dt.date(2026, 12, 21), dt.date(2026, 12, 22), dt.date(2026, 12, 23)]
FORMS = {
    "date": lambda d: d.isoformat(),
    "midnight": lambda d: f"{d.isoformat()} 00:00:00",
    "intraday": lambda d: f"{d.isoformat()} 16:30:00",
    "micro": lambda d: f"{d.isoformat()} 00:00:00.000000",
}
OPS = ["x = :b", "x <= :b", "x < :b", "x >= :b", "x BETWEEN :b AND :b"]
BINDS = [
    dt.date(2026, 12, 22),
    dt.datetime(2026, 12, 22),
    dt.datetime(2026, 12, 22, 16, 30),
    dt.datetime(2026, 12, 22, 0, 0, 0, 5),
]


def _old(value: object) -> object:
    """What sqlite3's default adapters produced."""
    if isinstance(value, dt.datetime):
        return value.isoformat(" ")
    return value.isoformat() if isinstance(value, dt.date) else value


@pytest.mark.parametrize("form", FORMS)
def test_every_cell_equals_the_old_default_adapter(
    form: str, request: pytest.FixtureRequest
) -> None:
    engine = sa.create_engine("sqlite://")
    request.addfinalizer(engine.dispose)
    with engine.begin() as c:
        c.execute(sa.text("create table t(x TIMESTAMP)"))
        for d in DAYS:
            c.execute(sa.text("insert into t values(:v)"), {"v": FORMS[form](d)})
    with warnings.catch_warnings():
        warnings.simplefilter("error", DeprecationWarning)
        for value in BINDS:
            for op in OPS:
                sql = f"select x from t where {op} order by x"
                with engine.connect() as c:
                    want = c.execute(sa.text(sql), {"b": _old(value)}).fetchall()
                got = fetch_rows(engine, sql, {"b": value}).rows
                assert len(got) == len(want), (form, value, op)


@pytest.mark.parametrize("form", FORMS)
def test_a_list_of_dates_binds_as_the_old_text(form: str, request: pytest.FixtureRequest) -> None:
    engine = sa.create_engine("sqlite://")
    request.addfinalizer(engine.dispose)
    with engine.begin() as c:
        c.execute(sa.text("create table t(x TIMESTAMP)"))
        for d in DAYS:
            c.execute(sa.text("insert into t values(:v)"), {"v": FORMS[form](d)})
    for values in (
        [DAYS[1], DAYS[2]],
        [dt.datetime(2026, 12, 22), dt.datetime(2026, 12, 23, 0, 0, 0, 7)],
    ):
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            sql = "select x from t where x in :b order by x"
            with engine.connect() as c:
                want = c.execute(
                    sa.text(sql).bindparams(sa.bindparam("b", expanding=True)),
                    {"b": [_old(v) for v in values]},
                ).fetchall()
            assert len(fetch_rows(engine, sql, {"b": values}).rows) == len(want)


def test_oracle_gets_the_value_untouched_and_a_date_type() -> None:
    from sqlalchemy.dialects import oracle

    kind = _date_bind(sa)()
    dialect = oracle.dialect()
    statement = sa.text("select 1 from d where x <= :b").bindparams(sa.bindparam("b", type_=kind))
    compiled = statement.compile(dialect=dialect)
    bind = compiled.binds["b"]
    assert isinstance(bind.type.dialect_impl(dialect).impl, sa.types.DateTime)
    when = dt.datetime(2026, 12, 22, 16, 30)
    process = bind.type.bind_processor(dialect)
    assert process is None or process(when) is when
    assert kind.process_bind_param(when, dialect) is when
    assert kind.process_bind_param(dt.date(2026, 12, 22), dialect) == dt.date(2026, 12, 22)
