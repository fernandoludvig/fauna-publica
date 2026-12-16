import threading
from datetime import datetime, timezone

import pytest

from pergunte.guard import AnswerCache, Budget, RateLimiter


class Clock:
    def __init__(self, iso_utc):
        self.t = datetime.fromisoformat(iso_utc).replace(tzinfo=timezone.utc)

    def __call__(self):
        return self.t


def test_cap_must_be_below_one_dollar(tmp_path):
    with pytest.raises(ValueError):
        Budget(tmp_path / "g.sqlite", cap_usd=1.0)


def test_reserve_refuses_over_cap(tmp_path):
    b = Budget(tmp_path / "g.sqlite", cap_usd=0.90)
    rid = b.reserve(0.89)
    b.settle(rid, 0.89)
    assert b.reserve(0.02) is None
    assert b.reserve(0.01) is not None


def test_settle_replaces_estimate_with_actual(tmp_path):
    b = Budget(tmp_path / "g.sqlite", cap_usd=0.90)
    rid = b.reserve(0.50)
    b.settle(rid, 0.01)
    assert b.spent_today() == pytest.approx(0.01)
    assert b.reserve(0.85) is not None


def test_resets_at_brasilia_midnight(tmp_path):
    clock = Clock("2026-12-17T02:59:00")  # 23:59 em Brasília (UTC-3), ainda dia 16
    b = Budget(tmp_path / "g.sqlite", cap_usd=0.90, now=clock)
    b.settle(b.reserve(0.90), 0.90)
    assert b.reserve(0.01) is None
    clock.t = datetime(2026, 12, 17, 3, 1, tzinfo=timezone.utc)  # 00:01 de 17 em Brasília
    assert b.reserve(0.01) is not None


def test_concurrent_reservations_respect_cap(tmp_path):
    b = Budget(tmp_path / "g.sqlite", cap_usd=0.90)
    accepted = []
    lock = threading.Lock()

    def worker():
        rid = b.reserve(0.05)
        if rid:
            with lock:
                accepted.append(rid)

    threads = [threading.Thread(target=worker) for _ in range(20)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(accepted) <= 18


def test_rate_limiter_per_ip_per_day(tmp_path):
    clock = Clock("2026-12-16T15:00:00")
    rl = RateLimiter(tmp_path / "g.sqlite", per_ip_per_day=2, now=clock, salt="s")
    assert rl.allow("1.2.3.4") and rl.allow("1.2.3.4")
    assert not rl.allow("1.2.3.4")
    assert rl.allow("5.6.7.8")
    clock.t = datetime(2026, 12, 17, 3, 1, tzinfo=timezone.utc)
    assert rl.allow("1.2.3.4")


def test_ip_not_stored_in_clear(tmp_path):
    path = tmp_path / "g.sqlite"
    RateLimiter(path, salt="s").allow("203.0.113.77")
    assert b"203.0.113.77" not in path.read_bytes()


def test_cache_normalizes(tmp_path):
    c = AnswerCache(tmp_path / "g.sqlite")
    c.put("Quanto a SAÚDE  pagou?", {"text": "x"})
    assert c.get("quanto a saude pagou?") == {"text": "x"}
    assert c.get("outra pergunta") is None


def _reserve_in_process(path, results):
    from pergunte.guard import Budget

    results.put(Budget(path, cap_usd=0.90).reserve(0.20) is not None)


def test_reservations_are_atomic_across_processes(tmp_path):
    # uvicorn --workers N: the thread lock does not cross processes, the database has to
    import multiprocessing as mp

    ctx = mp.get_context("spawn")
    results = ctx.Queue()
    path = tmp_path / "g.sqlite"
    Budget(path, cap_usd=0.90)  # create the schema first
    procs = [ctx.Process(target=_reserve_in_process, args=(path, results)) for _ in range(12)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    accepted = sum(results.get() for _ in procs)
    assert accepted <= 4


def test_cache_is_scoped_to_the_loaded_period(tmp_path):
    # loading a new month must not serve answers computed on the old period
    path = tmp_path / "g.sqlite"
    AnswerCache(path, namespace="2023-01 a 2025-12").put("quanto?", {"text": "velho"})
    assert AnswerCache(path, namespace="2023-01 a 2026-11").get("quanto?") is None
    assert AnswerCache(path, namespace="2023-01 a 2025-12").get("quanto?") == {"text": "velho"}
