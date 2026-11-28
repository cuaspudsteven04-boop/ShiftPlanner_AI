"""Servidor MCP (stdio) de ShiftPlanner AI.

Herramientas principales:
  - configurar_modelo: modifica trabajadores, estaciones y asignaciones reales.
  - ejecutar_simulacion: ejecuta el motor SimPy y devuelve métricas calculadas.
  - consultar_resultados: lee ejecuciones guardadas en SQLite.
  - validar_modelo: comprueba el caso de validación matemática manual.

Arranque: .venv313\\Scripts\\python.exe -m mcp_server.server
"""
from __future__ import annotations

import json
import os

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "shiftplanner.settings")

import anyio
import django

django.setup()

from mcp.server.lowlevel.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import CallToolResult, ListToolsResult, TextContent, Tool

from core import services
from core.constants import DEFAULT_DURATION, DEFAULT_SEED
from core.engine import run_simulation as engine_run

TOOLS = [
    Tool(
        name="configurar_modelo",
        description=(
            "Modifica trabajadores y estaciones reales en SQLite. Acepta operaciones create/update/delete, "
            "asignaciones y un guardado opcional del escenario. Devuelve la configuración resultante."
        ),
        inputSchema={
            "type": "object",
            "properties": {
                "workers": {
                    "type": "array",
                    "description": "Operaciones sobre trabajadores.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["create", "update", "delete"]},
                            "id": {"type": "integer"},
                            "name": {"type": "string"},
                            "skill_level": {"type": "integer", "minimum": 1, "maximum": 3},
                            "cost_per_hour": {"type": "number"},
                            "active": {"type": "boolean"},
                        },
                    },
                },
                "stations": {
                    "type": "array",
                    "description": "Operaciones sobre estaciones (entre 3 y 6).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "action": {"type": "string", "enum": ["create", "update", "delete"]},
                            "id": {"type": "integer"},
                            "name": {"type": "string"},
                            "process_time_minutes": {"type": "integer", "minimum": 1},
                            "capacity": {"type": "integer", "minimum": 1, "maximum": 3},
                            "arrival_interval_minutes": {"type": "integer", "minimum": 1},
                            "active": {"type": "boolean"},
                        },
                    },
                },
                "assignments": {
                    "type": "array",
                    "description": "Asignaciones worker_id -> station_id (null para desasignar).",
                    "items": {
                        "type": "object",
                        "properties": {
                            "worker_id": {"type": "integer"},
                            "station_id": {"type": ["integer", "null"]},
                        },
                        "required": ["worker_id"],
                    },
                },
                "save_as": {
                    "type": "string",
                    "description": "Opcional: inicial, alternativa_a, alternativa_b o actual.",
                },
            },
        },
    ),
    Tool(
        name="ejecutar_simulacion",
        description="Ejecuta SimPy sobre la configuración indicada y devuelve resultados reales.",
        inputSchema={
            "type": "object",
            "properties": {
                "duration_minutes": {"type": "integer", "minimum": 1, "default": DEFAULT_DURATION},
                "seed": {"type": "integer", "minimum": 1, "default": DEFAULT_SEED},
                "scenario": {
                    "type": "string",
                    "description": "inicial, alternativa_a, alternativa_b o actual (por defecto, actual).",
                },
                "demand_multiplier": {
                    "type": "number",
                    "description": "Opcional: >1 aumenta la demanda reduciendo los intervalos de llegada.",
                },
            },
        },
    ),
    Tool(
        name="consultar_resultados",
        description="Devuelve ejecuciones guardadas en la base de datos para un escenario.",
        inputSchema={
            "type": "object",
            "properties": {
                "scenario": {"type": "string", "description": "Slug del escenario."},
                "duration_minutes": {"type": "integer"},
                "limit": {"type": "integer", "minimum": 1, "default": 5},
            },
        },
    ),
    Tool(
        name="validar_modelo",
        description="Ejecuta la validación matemática manual y compara esperado frente a SimPy.",
        inputSchema={"type": "object", "properties": {}},
    ),
]


def _json_result(payload, is_error=False):
    return CallToolResult(
        content=[
            TextContent(
                type="text",
                text=json.dumps(payload, ensure_ascii=False, indent=2, default=str),
            )
        ],
        structuredContent=payload,
        isError=is_error,
    )


def _error_result(message):
    return _json_result({"ok": False, "error": str(message)}, is_error=True)


def tool_configurar_modelo(arguments):
    try:
        config = services.apply_config_changes(arguments or {})
        return _json_result(
            {
                "ok": True,
                "message": "Configuración modificada y guardada en SQLite.",
                "stations": len(config["stations"]),
                "workers": len(config["workers"]),
                "config": config,
            }
        )
    except Exception as exc:
        return _error_result(f"{type(exc).__name__}: {exc}")


def tool_ejecutar_simulacion(arguments):
    try:
        args = arguments or {}
        duration = int(args.get("duration_minutes", DEFAULT_DURATION))
        seed = int(args.get("seed", DEFAULT_SEED))
        slug = args.get("scenario") or "actual"
        multiplier = float(args.get("demand_multiplier", 1) or 1)
        if multiplier <= 0:
            raise ValueError("demand_multiplier debe ser mayor que cero.")

        if slug and slug != "actual":
            scenario = services.get_scenario(slug)
            if scenario is None:
                raise ValueError(f"No existe el escenario '{slug}'.")
            config = services.config_from_scenario(scenario)
        else:
            scenario, _ = services.get_current_snapshot_scenario()
            config = services.config_from_db()

        if multiplier != 1:
            config = json.loads(json.dumps(config))
            for station in config["stations"]:
                station["arrival_interval_minutes"] = max(
                    1, round(station["arrival_interval_minutes"] / multiplier)
                )
        results, run = services.run_config(
            config, duration=duration, seed=seed, scenario=scenario
        )
        return _json_result(
            {
                "ok": True,
                "run_id": run.id if run else None,
                "scenario": scenario.slug,
                "duration_minutes": duration,
                "seed": seed,
                "demand_multiplier": multiplier,
                "results": results,
            }
        )
    except Exception as exc:
        return _error_result(f"{type(exc).__name__}: {exc}")


def tool_consultar_resultados(arguments):
    try:
        args = arguments or {}
        slug = args.get("scenario") or "actual"
        scenario = services.get_scenario(slug)
        if scenario is None:
            raise ValueError(f"No existe el escenario '{slug}'.")
        queryset = services.SimulationRun.objects.filter(scenario=scenario)
        duration = args.get("duration_minutes")
        if duration:
            queryset = queryset.filter(duration_minutes=int(duration))
        limit = max(1, int(args.get("limit", 5)))
        runs = list(queryset[:limit])
        return _json_result(
            {
                "ok": True,
                "scenario": scenario.slug,
                "count": len(runs),
                "runs": [
                    {
                        "id": run.id,
                        "duration_minutes": run.duration_minutes,
                        "seed": run.seed,
                        "created_at": run.created_at.isoformat(),
                        "results": run.results,
                    }
                    for run in runs
                ],
            }
        )
    except Exception as exc:
        return _error_result(f"{type(exc).__name__}: {exc}")


def tool_validar_modelo(arguments):
    try:
        validation = services.manual_validation()
        return _json_result({"ok": validation["passed"], "validation": validation})
    except Exception as exc:
        return _error_result(f"{type(exc).__name__}: {exc}")


TOOL_HANDLERS = {
    "configurar_modelo": tool_configurar_modelo,
    "ejecutar_simulacion": tool_ejecutar_simulacion,
    "consultar_resultados": tool_consultar_resultados,
    "validar_modelo": tool_validar_modelo,
}


async def list_tools_handler(context, params):
    return ListToolsResult(tools=TOOLS)


async def call_tool_handler(context, params):
    handler = TOOL_HANDLERS.get(params.name)
    if handler is None:
        return _error_result(f"Herramienta desconocida: {params.name}")
    # El ORM de Django es síncrono: se ejecuta en un hilo de worker para no
    # bloquear el bucle de eventos de MCP.
    return await anyio.to_thread.run_sync(handler, params.arguments or {})


server = Server(
    "shiftplanner-ai",
    version="1.0.0",
    description="Servidor MCP del simulador inteligente de asignación de personal.",
    on_list_tools=list_tools_handler,
    on_call_tool=call_tool_handler,
)


async def main():
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)
