"""Motor de simulación por eventos discretos basado en SimPy.

Este módulo es independiente de Django: la aplicación web y el servidor MCP
utilizan exactamente la misma función ``run_simulation``.
"""
from __future__ import annotations

import random

import simpy


def speed_factor(skill_level):
    """Factor de velocidad del nivel 1..3 (1.00, 1.25, 1.50)."""
    level = max(1, min(3, int(skill_level)))
    return 1 + 0.25 * (level - 1)


def _round(value, digits=2):
    return round(float(value), digits)


def run_simulation(config):
    """Ejecuta una jornada y devuelve métricas reales calculadas con SimPy.

    ``config`` debe contener ``duration_minutes``, ``stations`` y ``workers``.
    Cada estación: id, name, process_time_minutes, capacity,
    arrival_interval_minutes y opcionalmente arrival_mode ("exponential"|"fixed").
    Cada trabajador: id, name, skill_level, active, station_id, cost_per_hour.
    """
    duration = int(config["duration_minutes"])
    if duration <= 0:
        raise ValueError("La duración debe ser mayor que cero.")
    seed = int(config.get("seed", 42))
    stations_cfg = list(config.get("stations") or [])
    workers_cfg = list(config.get("workers") or [])
    if not stations_cfg:
        raise ValueError("La configuración debe contener al menos una estación.")

    rng = random.Random(seed)
    env = simpy.Environment()
    states = {}

    for station in stations_cfg:
        sid = station["id"]
        assigned = [
            worker
            for worker in workers_cfg
            if worker.get("active", True) and worker.get("station_id") == sid
        ]
        capacity = min(int(station.get("capacity", 1)), len(assigned))
        avg_speed = (
            sum(speed_factor(worker["skill_level"]) for worker in assigned) / len(assigned)
            if assigned
            else speed_factor(1)
        )
        state = {
            "id": sid,
            "name": str(station.get("name", f"Estación {sid}")),
            "capacity": capacity,
            "avg_speed": avg_speed,
            "process_time": float(station["process_time_minutes"]),
            "records": [],
        }
        states[sid] = state
        resource = simpy.Resource(env, capacity=capacity) if capacity else None
        mode = station.get("arrival_mode", "exponential")
        base_interval = max(0.1, float(station.get("arrival_interval_minutes", 8)))

        def source(state=state, resource=resource, mode=mode, base_interval=base_interval):
            while env.now < duration:
                arrival = env.now

                def task(arrival=arrival, state=state, resource=resource):
                    record = {"arrival": arrival, "start": None, "finish": None}
                    state["records"].append(record)
                    with resource.request() as request:
                        yield request
                        record["start"] = env.now
                        yield env.timeout(state["process_time"] / state["avg_speed"])
                        record["finish"] = env.now

                if resource is None:
                    state["records"].append({"arrival": arrival, "start": None, "finish": None})
                else:
                    env.process(task())

                delay = (
                    base_interval
                    if mode == "fixed"
                    else max(0.5, rng.expovariate(1.0 / base_interval))
                )
                yield env.timeout(delay)

        env.process(source())

    env.run(until=duration)

    def summarize(records, capacity):
        completed = [r for r in records if r["finish"] is not None]
        waits = [
            (r["start"] if r["start"] is not None else duration) - r["arrival"]
            for r in records
        ]
        services = [r["finish"] - r["start"] for r in completed]
        busy = sum(
            min(r["finish"] if r["finish"] is not None else duration, duration) - r["start"]
            for r in records
            if r["start"] is not None
        )
        utilization = busy / (capacity * duration) if capacity and duration else 0.0
        return {
            "arrivals": len(records),
            "completed": len(completed),
            "pending": len(records) - len(completed),
            "avg_wait_minutes": _round(sum(waits) / len(waits)) if waits else 0.0,
            "max_wait_minutes": _round(max(waits)) if waits else 0.0,
            "avg_service_minutes": _round(sum(services) / len(services)) if services else 0.0,
            "utilization": _round(utilization, 4),
        }

    all_records = []
    station_results = []
    for station in stations_cfg:
        state = states[station["id"]]
        summary = summarize(state["records"], state["capacity"])
        summary["station_id"] = station["id"]
        summary["name"] = state["name"]
        summary["assigned_workers"] = sum(
            1
            for worker in workers_cfg
            if worker.get("active", True) and worker.get("station_id") == station["id"]
        )
        summary["effective_capacity"] = state["capacity"]
        station_results.append(summary)
        all_records.extend(state["records"])

    total = summarize(all_records, sum(state["capacity"] for state in states.values()))
    active_workers = [w for w in workers_cfg if w.get("active", True)]
    worker_count = len(active_workers)
    hours = duration / 60
    total["duration_minutes"] = duration
    total["seed"] = seed
    total["workers_total"] = worker_count
    total["stations_total"] = len(stations_cfg)
    total["productivity_per_hour"] = _round(total["completed"] / hours, 3)
    total["productivity_per_worker_hour"] = (
        _round(total["completed"] / (hours * worker_count), 3) if worker_count else 0.0
    )
    total["staff_cost_per_shift"] = _round(
        sum(float(w.get("cost_per_hour", 0)) * hours for w in active_workers)
    )
    total["station_results"] = station_results
    return total
