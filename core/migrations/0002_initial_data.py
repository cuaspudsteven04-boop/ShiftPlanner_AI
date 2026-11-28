"""Datos iniciales: 3 estaciones, 4 trabajadores y 3 escenarios comparables."""
from django.db import migrations

STATIONS = [
    ("Recepción", 0, 5, 1, 7),
    ("Ensamble", 1, 8, 2, 9),
    ("Control de calidad", 2, 6, 1, 10),
]
WORKERS = [
    ("Ana", 2, 22, 1),
    ("Luis", 1, 18, 2),
    ("Marta", 3, 28, 2),
    ("Pedro", 2, 24, 3),
]


def snapshot(station_objs, worker_objs, assignments=None, extra_station=None):
    stations = [
        {
            "id": item.id,
            "name": item.name,
            "process_time_minutes": item.process_time_minutes,
            "capacity": item.capacity,
            "arrival_interval_minutes": item.arrival_interval_minutes,
            "active": True,
        }
        for item in station_objs
    ]
    if extra_station:
        stations.append(
            {
                "id": max([s["id"] for s in stations], default=0) + 1,
                "name": extra_station["name"],
                "process_time_minutes": extra_station["process_time_minutes"],
                "capacity": extra_station["capacity"],
                "arrival_interval_minutes": extra_station["arrival_interval_minutes"],
                "active": True,
            }
        )
    assignment_map = assignments or {worker.name: worker.station_id for worker in worker_objs}
    workers = [
        {
            "id": item.id,
            "name": item.name,
            "skill_level": item.skill_level,
            "cost_per_hour": float(item.cost_per_hour),
            "active": True,
            "station_id": assignment_map.get(item.name, item.station_id),
        }
        for item in worker_objs
    ]
    return {"stations": stations, "workers": workers, "duration_minutes": 480, "seed": 42}


def seed(apps, schema_editor):
    Station = apps.get_model("core", "Station")
    Worker = apps.get_model("core", "Worker")
    Scenario = apps.get_model("core", "Scenario")

    if Station.objects.count() == 0:
        for name, order, process_time, capacity, interval in STATIONS:
            Station.objects.create(
                name=name,
                order=order,
                process_time_minutes=process_time,
                capacity=capacity,
                arrival_interval_minutes=interval,
                active=True,
            )
    if Worker.objects.count() == 0:
        for name, level, cost, station_id in WORKERS:
            Worker.objects.create(
                name=name,
                skill_level=level,
                cost_per_hour=cost,
                station_id=station_id,
                active=True,
            )

    stations = list(Station.objects.order_by("order", "id")[:6])
    workers = list(Worker.objects.order_by("id")[:6])
    if not stations or not workers:
        return

    scenarios = [
        (
            "inicial",
            "inicial",
            "Situación inicial",
            "Configuración de referencia: 3 estaciones y 4 trabajadores.",
            snapshot(stations, workers),
        ),
        (
            "alternativa_a",
            "alternativa_a",
            "Alternativa A",
            "Misma plantilla con dos trabajadores en Recepción y uno en Ensamble.",
            snapshot(stations, workers, {"Ana": stations[0].id, "Luis": stations[0].id, "Marta": stations[1].id, "Pedro": stations[2].id}),
        ),
        (
            "alternativa_b",
            "alternativa_b",
            "Alternativa B",
            "Se añade la estación Empaque y se reparte un trabajador por estación.",
            snapshot(
                stations,
                workers,
                {"Ana": stations[0].id, "Luis": stations[1].id, "Marta": stations[2].id, "Pedro": max(s.id for s in stations) + 1},
                {"name": "Empaque", "process_time_minutes": 4, "capacity": 2, "arrival_interval_minutes": 8},
            ),
        ),
    ]
    for slug, kind, name, description, config in scenarios:
        Scenario.objects.update_or_create(
            slug=slug,
            defaults={
                "name": name,
                "kind": kind,
                "description": description,
                "config": config,
                "is_active": True,
            },
        )


def reverse(apps, schema_editor):
    Scenario = apps.get_model("core", "Scenario")
    Station = apps.get_model("core", "Station")
    Worker = apps.get_model("core", "Worker")
    Scenario.objects.filter(slug__in=["inicial", "alternativa_a", "alternativa_b"]).delete()
    Worker.objects.all().delete()
    Station.objects.all().delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0001_initial")]
    operations = [migrations.RunPython(seed, reverse)]
