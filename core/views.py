"""Vistas de la aplicación web ShiftPlanner AI."""
import json

from django.contrib import messages
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django import get_version

from .charts import horizontal_bar_chart, stacked_bar_chart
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
from .forms import StationForm, WorkerForm
from .models import SimulationRun, Station, Worker
from .services import (
    CANONICAL_SLUGS,
    config_from_db,
    config_from_scenario,
    ensure_canonical_scenarios,
    get_current_snapshot_scenario,
    latest_run,
    manual_validation,
    process_command,
    run_current_simulation,
    snapshot_current,
    validate_counts,
)
from . import services

DURATION_CHOICES = [240, 480, 600, 720]


def health(request):
    """Endpoint ligero para sondeos del entorno o monitorización."""
    return JsonResponse(
        {
            "status": "ok",
            "service": "ShiftPlanner AI",
            "django": get_version(),
        }
    )


def _chart_rows(results):
    return results["station_results"] if results else []


def dashboard(request):
    ensure_canonical_scenarios()
    config = config_from_db()
    live = engine_run(config) if config["stations"] and config["workers"] else None
    rows = _chart_rows(live)
    recent = list(SimulationRun.objects.select_related("scenario").all()[:6])
    context = {
        "section": "dashboard",
        "station_count": Station.objects.count(),
        "worker_count": Worker.objects.count(),
        "scenario_count": len(CANONICAL_SLUGS),
        "live": live,
        "station_rows": rows,
        "recent": recent,
        "chart_completed": horizontal_bar_chart(
            "Tareas terminadas por estación", rows, "completed", "name", unit=" tareas", color="primary"
        ),
        "chart_wait": horizontal_bar_chart(
            "Espera media por estación", rows, "avg_wait_minutes", "name", unit=" min", color="warning"
        ),
        "limits": {
            "min_stations": MIN_STATIONS,
            "max_stations": MAX_STATIONS,
            "min_workers": MIN_WORKERS,
            "max_workers": MAX_WORKERS,
        },
    }
    return render(request, "core/dashboard.html", context)


def builder(request):
    ensure_canonical_scenarios()
    config = config_from_db()
    context = {
        "section": "builder",
        "stations": Station.objects.prefetch_related("workers").all(),
        "unassigned": Worker.objects.filter(station__isnull=True),
        "config": config,
        "limits": {
            "min_stations": MIN_STATIONS,
            "max_stations": MAX_STATIONS,
            "min_workers": MIN_WORKERS,
            "max_workers": MAX_WORKERS,
            "min_skill": MIN_SKILL,
            "max_skill": MAX_SKILL,
        },
    }
    return render(request, "core/builder.html", context)


def worker_form(request, pk=None):
    worker = get_object_or_404(Worker, pk=pk) if pk else None
    if request.method == "POST":
        if worker is None:
            try:
                validate_counts(worker_delta=1)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("builder")
        form = WorkerForm(request.POST, instance=worker)
        if form.is_valid():
            form.save()
            messages.success(request, f"Trabajador guardado: {form.instance.name}.")
            return redirect("builder")
    else:
        form = WorkerForm(instance=worker)
    return render(
        request,
        "core/worker_form.html",
        {"form": form, "worker": worker, "section": "builder", "title": "Editar trabajador" if worker else "Nuevo trabajador"},
    )


@require_POST
def worker_delete(request, pk):
    worker = get_object_or_404(Worker, pk=pk)
    try:
        validate_counts(worker_delta=-1)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("builder")
    name = worker.name
    worker.delete()
    messages.success(request, f"Se eliminó al trabajador {name}.")
    return redirect("builder")


def station_form(request, pk=None):
    station = get_object_or_404(Station, pk=pk) if pk else None
    if request.method == "POST":
        if station is None:
            try:
                validate_counts(station_delta=1)
            except ValueError as exc:
                messages.error(request, str(exc))
                return redirect("builder")
        form = StationForm(request.POST, instance=station)
        if form.is_valid():
            form.save()
            messages.success(request, f"Estación guardada: {form.instance.name}.")
            return redirect("builder")
    else:
        form = StationForm(instance=station)
    return render(
        request,
        "core/station_form.html",
        {"form": form, "station": station, "section": "builder", "title": "Editar estación" if station else "Nueva estación"},
    )


@require_POST
def station_delete(request, pk):
    station = get_object_or_404(Station, pk=pk)
    try:
        validate_counts(station_delta=-1)
    except ValueError as exc:
        messages.error(request, str(exc))
        return redirect("builder")
    name = station.name
    station.delete()
    messages.success(request, f"Se eliminó la estación {name}.")
    return redirect("builder")


@require_POST
def assign_worker(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"ok": False, "error": "JSON no válido."}, status=400)
    worker_id = payload.get("worker_id")
    station_id = payload.get("station_id")
    worker = Worker.objects.filter(pk=worker_id).first()
    if worker is None:
        return JsonResponse({"ok": False, "error": "Trabajador no encontrado."}, status=404)
    if station_id in (None, "", "null", 0, "0"):
        worker.station = None
    else:
        station = Station.objects.filter(pk=station_id).first()
        if station is None:
            return JsonResponse({"ok": False, "error": "Estación no encontrada."}, status=404)
        worker.station = station
    worker.save(update_fields=["station"])
    return JsonResponse(
        {
            "ok": True,
            "worker_id": worker.id,
            "worker": worker.name,
            "station_id": worker.station_id,
            "station": worker.station.name if worker.station else "Sin asignar",
        }
    )


def simulation(request):
    ensure_canonical_scenarios()
    scenario_choices = [
        ("actual", "Configuración actual"),
        *[(slug, dict((s, n) for s, k, n, d in services.SCENARIO_DEFINITIONS)[slug]) for slug in CANONICAL_SLUGS],
    ]
    results = None
    run = None
    duration = DEFAULT_DURATION
    seed = DEFAULT_SEED
    scenario_slug = "actual"
    if request.method == "POST":
        duration = int(request.POST.get("duration") or DEFAULT_DURATION)
        seed = int(request.POST.get("seed") or DEFAULT_SEED)
        scenario_slug = request.POST.get("scenario") or "actual"
        try:
            results, run = run_current_simulation(
                duration=duration, seed=seed, scenario_slug=scenario_slug
            )
            messages.success(request, f"Simulación de {duration} min ejecutada con SimPy.")
        except ValueError as exc:
            messages.error(request, str(exc))
    else:
        scenario, _ = get_current_snapshot_scenario()
        run = latest_run(scenario)
        if run:
            results = run.results
            duration = run.duration_minutes
            seed = run.seed
        else:
            results = engine_run(config_from_db())
    rows = _chart_rows(results)
    context = {
        "section": "simulation",
        "results": results,
        "run": run,
        "duration": duration,
        "seed": seed,
        "scenario_slug": scenario_slug,
        "duration_choices": DURATION_CHOICES,
        "scenario_choices": scenario_choices,
        "station_rows": rows,
        "assumptions": ASSUMPTIONS,
        "chart_completed": horizontal_bar_chart(
            "Tareas terminadas por estación", rows, "completed", "name", unit=" tareas", color="success"
        ),
        "chart_wait": horizontal_bar_chart(
            "Espera media por estación", rows, "avg_wait_minutes", "name", unit=" min", color="warning"
        ),
        "chart_stack": stacked_bar_chart(
            "Terminadas frente a pendientes",
            [{"label": item["name"], "completed": item["completed"], "pending": item["pending"]} for item in rows],
            [("completed", "success", "Terminadas"), ("pending", "danger", "Pendientes")],
            unit=" tareas",
        ),
    }
    return render(request, "core/simulation.html", context)


def scenarios(request):
    ensure_canonical_scenarios()
    duration = DEFAULT_DURATION
    comparison = False
    recommendation = None
    rows = []
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "save":
            slug = request.POST.get("scenario") or "inicial"
            if slug not in CANONICAL_SLUGS:
                messages.error(request, "Escenario no válido.")
            else:
                titles = {
                    "inicial": "Situación inicial",
                    "alternativa_a": "Alternativa A",
                    "alternativa_b": "Alternativa B",
                }
                snapshot_current(slug, titles[slug], "Guardado desde la sección de escenarios.", slug)
                messages.success(request, f"Guardé la configuración actual como {titles[slug]}.")
        elif action == "compare":
            duration = int(request.POST.get("duration") or DEFAULT_DURATION)
            rows, recommendation = services.compare_scenarios(duration=duration)
            comparison = True
            messages.success(request, "Comparación calculada con el motor de simulación.")
    if not rows:
        for scenario in services.ensure_canonical_scenarios():
            run = latest_run(scenario, duration=duration)
            results = run.results if run else engine_run(config_from_scenario(scenario))
            rows.append(
                {
                    "scenario": scenario,
                    "config": config_from_scenario(scenario),
                    "results": results,
                    "prediction": None,
                    "run": run,
                }
            )
    context = {
        "section": "scenarios",
        "rows": rows,
        "comparison": comparison,
        "recommendation": recommendation,
        "duration": duration,
        "duration_choices": DURATION_CHOICES,
        "chart_productivity": horizontal_bar_chart(
            "Productividad por hora-hombre",
            [{"label": row["scenario"].name, "value": row["results"]["productivity_per_worker_hour"]} for row in rows],
            "value",
            "label",
            unit=" tareas/h·persona",
            color="primary",
        ),
        "chart_wait": horizontal_bar_chart(
            "Espera media (min)",
            [{"label": row["scenario"].name, "value": row["results"]["avg_wait_minutes"]} for row in rows],
            "value",
            "label",
            unit=" min",
            color="warning",
        ),
        "chart_stack": stacked_bar_chart(
            "Terminadas frente a pendientes",
            [
                {
                    "label": row["scenario"].name,
                    "completed": row["results"]["completed"],
                    "pending": row["results"]["pending"],
                }
                for row in rows
            ],
            [("completed", "success", "Terminadas"), ("pending", "danger", "Pendientes")],
            unit=" tareas",
        ),
        "chart_prediction": (
            horizontal_bar_chart(
                "Predicción con un 10 % más de demanda (tareas terminadas)",
                [{"label": row["scenario"].name, "value": row["prediction"]["completed"]} for row in rows],
                "value",
                "label",
                unit=" tareas",
                color="info",
            )
            if comparison
            else None
        ),
    }
    return render(request, "core/scenarios.html", context)


def validation(request):
    data = manual_validation()
    comparison_rows = [
        {"label": "Valor esperado", "value": 6},
        {"label": "Simulado", "value": data["result"]["completed"]},
    ]
    context = {
        "section": "validation",
        "validation": data,
        "assumptions": ASSUMPTIONS,
        "chart_check": horizontal_bar_chart(
            "Comprobación: tareas terminadas",
            comparison_rows,
            "value",
            "label",
            unit=" tareas",
            color="success",
        ),
    }
    return render(request, "core/validation.html", context)


def assistant_page(request):
    return render(
        request,
        "core/assistant.html",
        {
            "section": "assistant",
            "examples": [
                "añadir trabajador Ana nivel 2",
                "configurar estación Ensamble tiempo 8 capacidad 2",
                "asignar Ana a Ensamble",
                "ejecutar simulación 480 minutos",
                "consultar resultados",
                "comparar escenarios",
                "guardar escenario alternativa a",
                "mostrar supuestos",
            ],
        },
    )


@require_POST
def assistant_command(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"reply": "No pude leer el mensaje enviado."}, status=400)
    try:
        response = process_command(payload.get("text", ""))
    except Exception as exc:  # se informa del error real, nunca se simula un resultado
        response = {
            "intent": "error",
            "reply": f"La orden no pudo ejecutarse: {type(exc).__name__}: {exc}",
            "data": {},
            "actions": [],
        }
    return JsonResponse(response)
