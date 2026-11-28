"""Servicios compartidos por la interfaz web, el asistente y el servidor MCP.

Todas las cifras que se muestran proceden de la base de datos o del motor
SimPy; ninguna respuesta se inventa.
"""
from __future__ import annotations

import copy
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from django.db import transaction

from .constants import (
    ASSUMPTIONS,
    DEFAULT_DURATION,
    DEFAULT_SEED,
    MAX_SKILL,
    MAX_STATIONS,
    MAX_WORKERS,
    MIN_SKILL,
    MIN_STATIONS,
    MIN_WORKERS,
)
from .engine import run_simulation as engine_run
from .models import Scenario, SimulationRun, Station, Worker

SCENARIO_DEFINITIONS = [
    (
        "inicial",
        "inicial",
        "Situación inicial",
        "Configuración actual de referencia del modelo.",
    ),
    (
        "alternativa_a",
        "alternativa_a",
        "Alternativa A",
        "Redistribución de trabajadores entre las estaciones existentes.",
    ),
    (
        "alternativa_b",
        "alternativa_b",
        "Alternativa B",
        "Estaciones adicionales con capacidad ampliada.",
    ),
]
CANONICAL_SLUGS = [item[0] for item in SCENARIO_DEFINITIONS]


# ---------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------
def normalize(text):
    """Normaliza texto en español para reconocer órdenes sin depender de tildes."""
    value = str(text or "").lower()
    value = "".join(
        char for char in unicodedata.normalize("NFD", value)
        if unicodedata.category(char) != "Mn"
    )
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def _get(data, *keys, default=None):
    for key in keys:
        if key in data and data[key] not in (None, ""):
            return data[key]
    return default


def _as_int(value, default=None):
    try:
        return int(float(str(value).replace(",", ".")))
    except (TypeError, ValueError):
        return default


def _as_decimal(value, default=None):
    try:
        return Decimal(str(value).replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        return default


def _html_escape(value):
    return str(value)


# ---------------------------------------------------------------------------
# Configuración
# ---------------------------------------------------------------------------
def config_from_db():
    """Devuelve un diccionario serializable con la configuración actual."""
    stations = list(Station.objects.all())
    station_ids = {station.id for station in stations}
    workers = list(Worker.objects.all())
    return {
        "stations": [
            {
                "id": station.id,
                "name": station.name,
                "process_time_minutes": station.process_time_minutes,
                "capacity": station.capacity,
                "arrival_interval_minutes": station.arrival_interval_minutes,
                "active": station.active,
            }
            for station in stations
        ],
        "workers": [
            {
                "id": worker.id,
                "name": worker.name,
                "skill_level": worker.skill_level,
                "speed_factor": 1 + 0.25 * (int(worker.skill_level) - 1),
                "cost_per_hour": float(worker.cost_per_hour),
                "active": worker.active,
                "station_id": worker.station_id if worker.station_id in station_ids else None,
                "station_name": worker.station.name if worker.station_id in station_ids and worker.station else "",
            }
            for worker in workers
        ],
        "duration_minutes": DEFAULT_DURATION,
        "seed": DEFAULT_SEED,
    }


def config_from_scenario(scenario):
    config = copy.deepcopy(scenario.config or {})
    config.setdefault("stations", [])
    config.setdefault("workers", [])
    config.setdefault("duration_minutes", DEFAULT_DURATION)
    config.setdefault("seed", DEFAULT_SEED)
    return config


def validate_counts(station_delta=0, worker_delta=0):
    stations = Station.objects.count() + station_delta
    workers = Worker.objects.count() + worker_delta
    if not MIN_STATIONS <= stations <= MAX_STATIONS:
        raise ValueError(
            f"El número de estaciones debe estar entre {MIN_STATIONS} y {MAX_STATIONS} "
            f"(se intentó dejar {stations})."
        )
    if not MIN_WORKERS <= workers <= MAX_WORKERS:
        raise ValueError(
            f"El número de trabajadores debe estar entre {MIN_WORKERS} y {MAX_WORKERS} "
            f"(se intentó dejar {workers})."
        )


def ensure_canonical_scenarios():
    """Garantiza que existan los tres escenarios exigidos."""
    for slug, kind, name, description in SCENARIO_DEFINITIONS:
        scenario, created = Scenario.objects.get_or_create(
            slug=slug,
            defaults={"name": name, "kind": kind, "description": description},
        )
        if created and Station.objects.exists():
            scenario.config = config_from_db()
            scenario.save(update_fields=["config"])
    return list(
        Scenario.objects.filter(slug__in=CANONICAL_SLUGS).order_by("id")
    )


def get_scenario(slug):
    return Scenario.objects.filter(slug=slug).first()


def snapshot_current(slug, name=None, description=None, kind="custom"):
    scenario, _ = Scenario.objects.get_or_create(
        slug=slug,
        defaults={
            "name": name or slug,
            "kind": kind,
            "description": description or "Copia de la configuración actual.",
        },
    )
    scenario.config = config_from_db()
    if name:
        scenario.name = name
    scenario.save()
    return scenario


def get_current_snapshot_scenario():
    """Escenario 'actual' usado para ejecutar la configuración vigente."""
    title = dict((slug, name) for slug, _, name, _ in SCENARIO_DEFINITIONS)
    return snapshot_current("actual", "Configuración actual", "Copia automática de la configuración vigente.", "custom"), title


@transaction.atomic
def apply_config_changes(payload):
    """Aplica cambios atómicos de trabajadores, estaciones y asignaciones.

    Acepta claves en inglés y en español para que el servidor MCP sea cómodo
    de usar desde clientes en español.
    """
    payload = payload or {}
    stations_ops = payload.get("stations") or payload.get("estaciones") or []
    workers_ops = payload.get("workers") or payload.get("trabajadores") or []
    assignments = payload.get("assignments") or payload.get("asignaciones") or []

    for op in stations_ops:
        action = normalize(_get(op, "action", "accion", default="update"))
        pk = _get(op, "id", "station_id", "estacion_id")
        name = _get(op, "name", "nombre")
        if action in ("create", "crear", "add", "anadir", "nuevo"):
            validate_counts(station_delta=1)
            order = _as_int(_get(op, "order", "orden", default=Station.objects.count()), 0)
            station = Station(
                name=str(name or f"Estación {Station.objects.count() + 1}"),
                order=order,
                process_time_minutes=_as_int(_get(op, "process_time_minutes", "tiempo_base", "tiempo", default=6), 6),
                capacity=_as_int(_get(op, "capacity", "capacidad", default=1), 1),
                arrival_interval_minutes=_as_int(
                    _get(op, "arrival_interval_minutes", "intervalo_llegada", "llegadas", default=8), 8
                ),
                active=bool(_get(op, "active", "activa", default=True)),
            )
            station.full_clean()
            station.save()
            continue
        station = Station.objects.filter(pk=pk).first()
        if station is None:
            raise ValueError(f"No existe la estación con id {pk}.")
        if action in ("delete", "eliminar", "borrar", "remove", "quitar"):
            validate_counts(station_delta=-1)
            station.delete()
            continue
        updates = {}
        if name:
            updates["name"] = str(name)
        for field, keys in (
            ("order", ("order", "orden")),
            ("process_time_minutes", ("process_time_minutes", "tiempo_base", "tiempo")),
            ("capacity", ("capacity", "capacidad")),
            ("arrival_interval_minutes", ("arrival_interval_minutes", "intervalo_llegada", "llegadas")),
        ):
            value = _get(op, *keys)
            if value is not None:
                parsed = _as_int(value)
                if parsed is not None:
                    updates[field] = parsed
        if _get(op, "active", "activa") is not None:
            updates["active"] = bool(_get(op, "active", "activa"))
        for field, value in updates.items():
            setattr(station, field, value)
        station.full_clean()
        station.save()

    for op in workers_ops:
        action = normalize(_get(op, "action", "accion", default="update"))
        pk = _get(op, "id", "worker_id", "trabajador_id")
        name = _get(op, "name", "nombre")
        if action in ("create", "crear", "add", "anadir", "nuevo"):
            validate_counts(worker_delta=1)
            worker = Worker(
                name=str(name or f"Trabajador {Worker.objects.count() + 1}"),
                skill_level=_as_int(_get(op, "skill_level", "nivel", "level", default=1), 1),
                cost_per_hour=_as_decimal(_get(op, "cost_per_hour", "coste_por_hora", "costo", default=20), Decimal("20")),
                active=bool(_get(op, "active", "activo", default=True)),
            )
            worker.full_clean()
            worker.save()
            continue
        worker = Worker.objects.filter(pk=pk).first()
        if worker is None:
            raise ValueError(f"No existe el trabajador con id {pk}.")
        if action in ("delete", "eliminar", "borrar", "remove", "quitar"):
            validate_counts(worker_delta=-1)
            worker.delete()
            continue
        updates = {}
        if name:
            updates["name"] = str(name)
        skill = _get(op, "skill_level", "nivel", "level")
        if skill is not None:
            updates["skill_level"] = _as_int(skill, worker.skill_level)
        cost = _get(op, "cost_per_hour", "coste_por_hora", "costo")
        if cost is not None:
            updates["cost_per_hour"] = _as_decimal(cost, worker.cost_per_hour)
        if _get(op, "active", "activo") is not None:
            updates["active"] = bool(_get(op, "active", "activo"))
        for field, value in updates.items():
            setattr(worker, field, value)
        worker.full_clean()
        worker.save()

    for assignment in assignments:
        worker_id = _get(assignment, "worker_id", "trabajador_id", "id")
        station_id = _get(assignment, "station_id", "estacion_id")
        worker = Worker.objects.filter(pk=worker_id).first()
        if worker is None:
            raise ValueError(f"No existe el trabajador con id {worker_id}.")
        if station_id in (None, "", "null", 0, "0"):
            worker.station = None
        else:
            station = Station.objects.filter(pk=station_id).first()
            if station is None:
                raise ValueError(f"No existe la estación con id {station_id}.")
            worker.station = station
        worker.save(update_fields=["station"])

    save_as = _get(payload, "save_as", "guardar_como")
    if save_as:
        slug = normalize(save_as).replace(" ", "_")
        if slug not in CANONICAL_SLUGS and slug != "actual":
            raise ValueError(f"El escenario '{save_as}' no existe.")
        snapshot_current(slug)

    return config_from_db()


# ---------------------------------------------------------------------------
# Simulación, comparación, predicción y recomendación
# ---------------------------------------------------------------------------
def run_config(config, duration=DEFAULT_DURATION, seed=DEFAULT_SEED, scenario=None):
    cfg = copy.deepcopy(config)
    cfg["duration_minutes"] = int(duration)
    cfg["seed"] = int(seed)
    results = engine_run(cfg)
    run = None
    if scenario is not None:
        run = SimulationRun.objects.create(
            scenario=scenario,
            duration_minutes=cfg["duration_minutes"],
            seed=cfg["seed"],
            results=results,
        )
    return results, run


def run_current_simulation(duration=DEFAULT_DURATION, seed=DEFAULT_SEED, scenario_slug=None):
    if scenario_slug and scenario_slug != "actual":
        scenario = get_scenario(scenario_slug)
        if scenario is None:
            raise ValueError(f"No existe el escenario '{scenario_slug}'.")
        config = config_from_scenario(scenario)
    else:
        scenario, _ = get_current_snapshot_scenario()
        config = config_from_db()
    return run_config(config, duration=duration, seed=seed, scenario=scenario)


def latest_run(scenario, duration=None):
    queryset = SimulationRun.objects.filter(scenario=scenario)
    if duration:
        queryset = queryset.filter(duration_minutes=duration)
    return queryset.first()


def predict_demand_plus_10(config, duration, seed):
    """Predicción: misma jornada con un 10 % más de demanda (intervalos ×0,9)."""
    cfg = copy.deepcopy(config)
    cfg["duration_minutes"] = int(duration)
    cfg["seed"] = int(seed)
    for station in cfg["stations"]:
        station["arrival_interval_minutes"] = max(
            1, round(float(station["arrival_interval_minutes"]) * 0.9)
        )
    return engine_run(cfg)


def build_recommendation(rows):
    """Recomendación derivada únicamente de las métricas calculadas."""
    if not rows:
        return "No hay resultados calculados para emitir una recomendación."
    ranked = sorted(
        rows,
        key=lambda row: (
            -row["results"]["productivity_per_worker_hour"],
            row["results"]["avg_wait_minutes"],
            row["results"]["pending"],
        ),
    )
    best = ranked[0]
    baseline = rows[0]
    results = best["results"]
    base = baseline["results"]
    diff_prod = round(results["productivity_per_worker_hour"] - base["productivity_per_worker_hour"], 3)
    diff_wait = round(results["avg_wait_minutes"] - base["avg_wait_minutes"], 2)
    if best["scenario"].slug == baseline["scenario"].slug:
        headline = "La situación inicial es la mejor de las tres configuraciones evaluadas."
    else:
        headline = f"Se recomienda adoptar {best['scenario'].name}."
    return (
        f"{headline} Es la opción con mayor productividad por hora-hombre "
        f"({results['productivity_per_worker_hour']} tareas/hora-hombre), "
        f"una espera media de {results['avg_wait_minutes']} min y "
        f"{results['pending']} tareas pendientes al final de la jornada. "
        f"Frente a la situación inicial ({base['productivity_per_worker_hour']} por hora-hombre "
        f"y {base['avg_wait_minutes']} min de espera), la diferencia es "
        f"{diff_prod:+} tareas/hora-hombre y {diff_wait:+} min de espera media. "
        f"Bajo la predicción calculada con un 10 % más de demanda, esta opción terminaría "
        f"{best['prediction']['completed']} tareas con {best['prediction']['pending']} pendientes."
    )


def compare_scenarios(duration=DEFAULT_DURATION, seed=DEFAULT_SEED):
    scenarios = ensure_canonical_scenarios()
    rows = []
    for scenario in scenarios:
        config = config_from_scenario(scenario)
        results, run = run_config(config, duration=duration, seed=seed, scenario=scenario)
        prediction = predict_demand_plus_10(config, duration, seed)
        rows.append(
            {
                "scenario": scenario,
                "config": config,
                "results": results,
                "prediction": prediction,
                "run": run,
            }
        )
    return rows, build_recommendation(rows)


def manual_validation():
    """Comprobación matemática manual frente al resultado real de SimPy."""
    config = {
        "stations": [
            {
                "id": 1,
                "name": "Estación de validación",
                "process_time_minutes": 5,
                "capacity": 1,
                "arrival_interval_minutes": 10,
                "arrival_mode": "fixed",
            }
        ],
        "workers": [
            {
                "id": 1,
                "name": "Operario de validación",
                "skill_level": 1,
                "cost_per_hour": 20,
                "active": True,
                "station_id": 1,
            }
        ],
        "duration_minutes": 60,
        "seed": 1,
    }
    result = engine_run(config)
    expected = {
        "arrivals": 6,
        "completed": 6,
        "pending": 0,
        "avg_wait_minutes": 0.0,
        "productivity_per_hour": 6.0,
        "productivity_per_worker_hour": 6.0,
        "utilization": 0.5,
    }
    checks = []
    for key, value in expected.items():
        obtained = result[key]
        checks.append(
            {
                "metric": key,
                "expected": value,
                "obtained": obtained,
                "ok": abs(float(value) - float(obtained)) < 0.001,
            }
        )
    return {
        "config": config,
        "result": result,
        "checks": checks,
        "passed": all(check["ok"] for check in checks),
        "steps": [
            "Llegadas fijas cada 10 min empezando en 0: 0, 10, 20, 30, 40 y 50 → 6 tareas.",
            "Velocidad del operario nivel 1: 1 + 0,25 × (1 − 1) = 1,00.",
            "Tiempo de servicio por tarea: 5 min ÷ 1,00 = 5 min.",
            "Con una sola estación y capacidad 1, se atienden las 6 tareas en 30 min, sin cola.",
            "Espera media: (0 + 0 + 0 + 0 + 0 + 0) ÷ 6 = 0 min.",
            "Productividad: 6 tareas ÷ 1 h = 6 tareas/h; con 1 trabajador, 6 tareas/hora-hombre.",
            "Utilización: 30 min ocupados ÷ (1 × 60 min) = 0,5 (50 %).",
        ],
    }


# ---------------------------------------------------------------------------
# Asistente de texto y voz
# ---------------------------------------------------------------------------
def _find_worker(fragment):
    text = normalize(fragment)
    match = re.search(r"\b(?:trabajador|worker)\s+(\d+)", text)
    if match:
        worker = Worker.objects.filter(pk=int(match.group(1))).first()
        if worker:
            return worker
    best = None
    for worker in Worker.objects.all():
        name = normalize(worker.name)
        if name and name in text and (best is None or len(name) > len(normalize(best.name))):
            best = worker
    return best


def _find_station(fragment):
    text = normalize(fragment)
    match = re.search(r"\b(?:estacion|station)\s+(\d+)", text)
    if match:
        station = Station.objects.filter(pk=int(match.group(1))).first()
        if station:
            return station
    best = None
    for station in Station.objects.all():
        name = normalize(station.name)
        if name and name in text and (best is None or len(name) > len(normalize(best.name))):
            best = station
    return best


def _extract_name(fragment, stop_words=()):
    text = normalize(fragment)
    text = re.sub(r"^(?:el|la|los|las|un|una|nuevo|nueva|como)\s+", "", text)
    pattern = r"\b(?:" + "|".join(stop_words) + r")\b" if stop_words else None
    if pattern:
        text = re.split(pattern, text, maxsplit=1)[0]
    return text.strip(" .,")


def _parse_duration(text):
    match = re.search(r"(\d+(?:[.,]\d+)?)\s*(?:horas?|h)\b", text)
    if match:
        return max(1, round(float(match.group(1).replace(",", ".")) * 60))
    match = re.search(r"(\d+)\s*(?:minutos?|min)\b", text)
    if match:
        return max(1, int(match.group(1)))
    if "media jornada" in text:
        return 240
    if "jornada completa" in text:
        return 480
    return DEFAULT_DURATION


def _format_metrics(results):
    return (
        f"Se terminaron {results['completed']} de {results['arrivals']} tareas generadas "
        f"({results['pending']} pendientes). Productividad: {results['productivity_per_hour']} "
        f"tareas/h y {results['productivity_per_worker_hour']} por hora-hombre. "
        f"Espera media: {results['avg_wait_minutes']} min; espera máxima: "
        f"{results['max_wait_minutes']} min; utilización: {results['utilization']}."
    )


def _reply(intent, message, data=None, actions=None):
    return {
        "intent": intent,
        "reply": message,
        "data": data or {},
        "actions": actions or [],
    }


@transaction.atomic
def process_command(text):
    """Interpreta y ejecuta órdenes reales en español."""
    original = str(text or "").strip()
    command = normalize(original)
    if not command:
        return _reply("vacio", "Escribe o dicta una orden para poder ejecutarla.")

    if any(word in command for word in ("ayuda", "comandos", "que puedes hacer")):
        return _reply(
            "ayuda",
            "Puedes decirme: 'añadir trabajador Ana nivel 2', 'eliminar trabajador Pedro', "
            "'configurar estación Ensamble tiempo 8 capacidad 2', 'asignar Ana a Ensamble', "
            "'ejecutar simulación 480 minutos', 'consultar resultados', 'comparar escenarios', "
            "'guardar escenario alternativa a', 'mostrar supuestos' o 'listar trabajadores'.",
        )

    if any(word in command for word in ("supuestos", "suposiciones")):
        return _reply("supuestos", "Supuestos del modelo:\n- " + "\n- ".join(ASSUMPTIONS), {"assumptions": ASSUMPTIONS})

    if "comparar" in command or "escenarios" in command:
        duration = _parse_duration(command)
        rows, recommendation = compare_scenarios(duration=duration)
        summary = [
            {
                "scenario": row["scenario"].name,
                "completed": row["results"]["completed"],
                "productivity": row["results"]["productivity_per_worker_hour"],
                "wait": row["results"]["avg_wait_minutes"],
            }
            for row in rows
        ]
        return _reply(
            "comparar",
            f"Comparación calculada para {duration} min: "
            + "; ".join(
                f"{item['scenario']}: {item['completed']} tareas, "
                f"{item['productivity']}/hora-hombre, espera {item['wait']} min"
                for item in summary
            )
            + ". " + recommendation,
            {"rows": summary, "recommendation": recommendation},
            ["refresh_scenarios", "refresh_dashboard"],
        )

    if "resultado" in command or "ultima simulacion" in command:
        scenario, _ = get_current_snapshot_scenario()
        run = latest_run(scenario)
        if run is None:
            return _reply(
                "resultados",
                "Todavía no hay simulaciones guardadas para la configuración actual. "
                "Puedes ejecutar una con: 'ejecutar simulación 480 minutos'.",
            )
        return _reply(
            "resultados",
            f"Última simulación guardada ({run.duration_minutes} min, semilla {run.seed}): "
            + _format_metrics(run.results),
            {"run_id": run.id, "results": run.results},
        )

    if re.search(r"\b(simular|simulacion|simula|ejecutar)\b", command):
        duration = _parse_duration(command)
        slug = None
        if "escenario" in command:
            for item in ("alternativa_a", "alternativa_b", "inicial", "actual"):
                if item.replace("_", " ") in command:
                    slug = item
                    break
        results, run = run_current_simulation(duration=duration, scenario_slug=slug)
        return _reply(
            "simular",
            f"Simulación ejecutada con el motor SimPy ({duration} min, semilla {DEFAULT_SEED}): "
            + _format_metrics(results),
            {"run_id": run.id if run else None, "results": results},
            ["refresh_dashboard", "refresh_simulation"],
        )

    match = re.search(r"guardar\s+(?:como\s+)?(?:escenario\s+)?(inicial|alternativa\s*a|alternativa\s*b|actual)", command)
    if match:
        slug = match.group(1).replace(" ", "_")
        titles = {
            "inicial": "Situación inicial",
            "alternativa_a": "Alternativa A",
            "alternativa_b": "Alternativa B",
            "actual": "Configuración actual",
        }
        scenario = snapshot_current(slug, titles[slug], "Guardado mediante el asistente.")
        return _reply(
            "guardar_escenario",
            f"Guardé la configuración actual como '{scenario.name}' con "
            f"{len(scenario.config['stations'])} estaciones y "
            f"{len(scenario.config['workers'])} trabajadores.",
            {"scenario": scenario.slug},
            ["refresh_scenarios"],
        )

    if "nivel" in command and not any(
        word in command for word in ("anadir", "agregar", "crear", "nuevo")
    ):
        worker = _find_worker(command)
        level = _as_int(re.search(r"nivel\s+(\d)", command).group(1)) if re.search(r"nivel\s+(\d)", command) else None
        if worker and level and MIN_SKILL <= level <= MAX_SKILL:
            worker.skill_level = level
            worker.save(update_fields=["skill_level"])
            return _reply(
                "configurar_trabajador",
                f"Actualicé a {worker.name}: nivel {worker.skill_level}, "
                f"factor de velocidad {worker.speed_factor:.2f}.",
                {"worker_id": worker.id, "skill_level": worker.skill_level},
                ["refresh_builder"],
            )
        return _reply("error", f"No pude cambiar el nivel. Indica un trabajador existente y un nivel entre {MIN_SKILL} y {MAX_SKILL}.")

    if (
        "estacion" in command
        and any(word in command for word in ("tiempo", "capacidad", "llegadas", "intervalo"))
        and not any(word in command for word in ("anadir", "agregar", "crear", "nueva"))
    ):
        keyword = next(word for word in ("tiempo", "capacidad", "llegadas", "intervalo") if word in command)
        station = _find_station(command.split(keyword)[0])
        if station is None:
            return _reply("error", "No encontré esa estación. Usa el nombre exacto de una estación existente.")
        changes = []
        for word, field, limit in (("tiempo", "process_time_minutes", None), ("capacidad", "capacity", 3), ("llegadas", "arrival_interval_minutes", None), ("intervalo", "arrival_interval_minutes", None)):
            match = re.search(rf"{word}\s+(?:de\s+)?(\d+)", command)
            if match:
                value = int(match.group(1))
                if limit and value > limit:
                    return _reply("error", f"El valor máximo para {word} es {limit}.")
                setattr(station, field, value)
                changes.append(f"{word} {value}")
        if changes:
            station.full_clean()
            station.save()
            return _reply(
                "configurar_estacion",
                f"Actualicé la estación {station.name}: " + ", ".join(changes) + ".",
                {"station_id": station.id},
                ["refresh_builder"],
            )
        return _reply("error", "Indica al menos un valor numérico, por ejemplo: 'estación Ensamble tiempo 8 capacidad 2'.")

    match = re.search(r"(?:anadir|agregar|crear|nuevo)\s+(?:trabajador|worker)\s+(.+)", command)
    if match:
        fragment = match.group(1)
        name = _extract_name(fragment, ("nivel", "con", "coste", "costo"))
        level_match = re.search(r"nivel\s+(\d)", fragment)
        cost_match = re.search(r"(?:coste|costo)\s+(\d+(?:[.,]\d+)?)", fragment)
        if not name:
            return _reply("error", "Debes indicar el nombre del trabajador.")
        try:
            validate_counts(worker_delta=1)
        except ValueError as exc:
            return _reply("error", str(exc))
        level = int(level_match.group(1)) if level_match else 1
        if not MIN_SKILL <= level <= MAX_SKILL:
            return _reply("error", f"El nivel debe estar entre {MIN_SKILL} y {MAX_SKILL}.")
        cost = Decimal(cost_match.group(1).replace(",", ".")) if cost_match else Decimal("20")
        worker = Worker.objects.create(name=name, skill_level=level, cost_per_hour=cost)
        return _reply(
            "crear_trabajador",
            f"Creé al trabajador {worker.name} con nivel {worker.skill_level} "
            f"y coste {worker.cost_per_hour} por hora.",
            {"worker_id": worker.id},
            ["refresh_builder"],
        )

    match = re.search(r"(?:eliminar|borrar|quitar)\s+(?:trabajador|worker)\s+(.+)", command)
    if match:
        worker = _find_worker(match.group(1))
        if worker is None:
            return _reply("error", "No encontré ese trabajador.")
        try:
            validate_counts(worker_delta=-1)
        except ValueError as exc:
            return _reply("error", str(exc))
        name = worker.name
        worker.delete()
        return _reply("eliminar_trabajador", f"Eliminé al trabajador {name}.", {}, ["refresh_builder"])

    match = re.search(r"(?:anadir|agregar|crear|nueva)\s+(?:estacion|station)\s+(.+)", command)
    if match:
        name = _extract_name(match.group(1), ("tiempo", "capacidad", "llegadas", "con"))
        if not name:
            return _reply("error", "Debes indicar el nombre de la estación.")
        try:
            validate_counts(station_delta=1)
        except ValueError as exc:
            return _reply("error", str(exc))
        station = Station.objects.create(
            name=name,
            order=Station.objects.count(),
            process_time_minutes=6,
            capacity=1,
            arrival_interval_minutes=8,
        )
        return _reply(
            "crear_estacion",
            f"Creé la estación {station.name} con tiempo base {station.process_time_minutes} min, "
            f"capacidad {station.capacity} e intervalo de llegada {station.arrival_interval_minutes} min.",
            {"station_id": station.id},
            ["refresh_builder"],
        )

    match = re.search(r"(?:eliminar|borrar|quitar)\s+(?:estacion|station)\s+(.+)", command)
    if match:
        station = _find_station(match.group(1))
        if station is None:
            return _reply("error", "No encontré esa estación.")
        try:
            validate_counts(station_delta=-1)
        except ValueError as exc:
            return _reply("error", str(exc))
        name = station.name
        station.delete()
        return _reply("eliminar_estacion", f"Eliminé la estación {name}.", {}, ["refresh_builder"])

    match = re.search(r"(?:asignar|mover|poner|cambiar)\s+(.+?)\s+(?:a|hacia|en)\s+(.+)", command)
    if match:
        worker = _find_worker(match.group(1))
        station = _find_station(match.group(2))
        if worker is None or station is None:
            return _reply("error", "No reconocí el trabajador o la estación. Usa nombres existentes.")
        worker.station = station
        worker.save(update_fields=["station"])
        return _reply(
            "asignar",
            f"Asigné a {worker.name} a la estación {station.name}.",
            {"worker_id": worker.id, "station_id": station.id},
            ["refresh_builder"],
        )

    if any(word in command for word in ("listar", "mostrar", "ver")) and any(
        word in command for word in ("trabajadores", "estaciones", "equipo")
    ):
        stations = list(Station.objects.all())
        workers = list(Worker.objects.all())
        text = "Estaciones: " + ", ".join(
            f"{item.name} (id {item.id}, {item.process_time_minutes} min, cap. {item.capacity})"
            for item in stations
        ) + ". Trabajadores: " + ", ".join(
            f"{item.name} (id {item.id}, nivel {item.skill_level}, "
            f"{item.station.name if item.station else 'sin asignar'})"
            for item in workers
        ) + "."
        return _reply("listar", text, {"stations": config_from_db()["stations"], "workers": config_from_db()["workers"]})

    return _reply(
        "no_reconocido",
        "No reconocí esa orden. Escribe 'ayuda' para ver los comandos disponibles. "
        "No he modificado ni calculado nada.",
    )


def format_results_text(results):
    """Texto plano para respuestas MCP a partir de resultados reales."""
    return _format_metrics(results)
