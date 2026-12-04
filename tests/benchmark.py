import tempfile, time, statistics, copy, json
from pathlib import Path
from opsutopia.storage import Store
from opsutopia.world import new_world, event

with tempfile.TemporaryDirectory() as d:
    s = Store(Path(d) / "bench.sqlite")
    for i in range(60):
        w = new_world(
            name="合成负载 " + str(i), mode="manual", scenario_id="product-studio"
        )
        for j in range(100):
            event(w, "product", "say", "合成事件用于测量，非真实模型输出。" * 12)
        s.put("bench", w)
    timings = []
    for _ in range(100):
        t = time.perf_counter()
        s.list("bench")
        timings.append((time.perf_counter() - t) * 1000)
    reads = []
    for _ in range(100):
        t = time.perf_counter()
        s.events("bench", w["id"], 50, 50)
        reads.append((time.perf_counter() - t) * 1000)
    print(
        json.dumps(
            {
                "fixture": "60 runs × 101 synthetic events; 100 sequential reads",
                "list_ms_p50": round(statistics.median(timings), 3),
                "list_ms_p95": round(sorted(timings)[94], 3),
                "events_50_ms_p50": round(statistics.median(reads), 3),
                "events_50_ms_p95": round(sorted(reads)[94], 3),
            },
            ensure_ascii=False,
        )
    )
