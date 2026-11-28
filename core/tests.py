"""Pruebas funcionales de ShiftPlanner AI."""
import json

from django.test import Client, TestCase
from django.urls import reverse

from . import services
from .engine import run_simulation
from .models import Scenario, SimulationRun, Station, Worker


class InitialDataTest(TestCase):
    def test_datos_iniciales_y_limites(self):
        self.assertEqual(Station.objects.count(), 3)
        self.assertEqual(Worker.objects.count(), 4)
        self.assertEqual(Scenario.objects.filter(slug__in=("inicial", "alternativa_a", "alternativa_b")).count(), 3)
        services.validate_counts(station_delta=1)
        services.validate_counts(worker_delta=1)
        with self.assertRaises(ValueError):
            services.validate_counts(station_delta=-1)
        with self.assertRaises(ValueError):
            services.validate_counts(worker_delta=3)


class EngineTest(TestCase):
    def test_validacion_matematica_manual(self):
        validation = services.manual_validation()
        self.assertTrue(validation["passed"])
        for check in validation["checks"]:
            self.assertTrue(check["ok"], check)

    def test_resultado_determinista(self):
        config = services.config_from_db()
        first = run_simulation(config)
        second = run_simulation(config)
        self.assertEqual(first, second)
        self.assertGreater(first["completed"], 0)
        self.assertGreaterEqual(first["avg_wait_minutes"], 0)


class ScenarioTest(TestCase):
    def test_comparacion_y_prediccion_usan_el_motor(self):
        rows, recommendation = services.compare_scenarios(duration=240)
        self.assertEqual(len(rows), 3)
        self.assertEqual([row["scenario"].slug for row in rows], ["inicial", "alternativa_a", "alternativa_b"])
        for row in rows:
            self.assertIn("completed", row["results"])
            self.assertIn("completed", row["prediction"])
            self.assertIsNotNone(row["run"])
        best = max(rows, key=lambda row: row["results"]["productivity_per_worker_hour"])
        self.assertIn(best["scenario"].name, recommendation)
        self.assertIn("10 %", recommendation)
        self.assertEqual(SimulationRun.objects.filter(scenario__slug__in=["inicial", "alternativa_a", "alternativa_b"]).count(), 3)

    def test_alternativas_son_configuraciones_distintas(self):
        services.ensure_canonical_scenarios()
        first = services.config_from_scenario(Scenario.objects.get(slug="inicial"))
        second = services.config_from_scenario(Scenario.objects.get(slug="alternativa_a"))
        third = services.config_from_scenario(Scenario.objects.get(slug="alternativa_b"))
        self.assertNotEqual(first, second)
        self.assertNotEqual(first, third)
        self.assertEqual(len(third["stations"]), 4)


class AssistantTest(TestCase):
    def test_ordenes_reales_de_texto(self):
        before_workers = Worker.objects.count()
        response = services.process_command("añadir trabajador Lucia nivel 3")
        self.assertEqual(response["intent"], "crear_trabajador")
        self.assertEqual(Worker.objects.count(), before_workers + 1)
        worker = Worker.objects.get(name="lucia")
        self.assertEqual(worker.skill_level, 3)

        response = services.process_command("asignar lucia a Ensamble")
        self.assertEqual(response["intent"], "asignar")
        worker.refresh_from_db()
        self.assertEqual(worker.station.name, "Ensamble")

        response = services.process_command("configurar estación Ensamble tiempo 7 capacidad 2")
        self.assertEqual(response["intent"], "configurar_estacion")
        self.assertEqual(Station.objects.get(name="Ensamble").process_time_minutes, 7)

        response = services.process_command("ejecutar simulación 240 minutos")
        self.assertEqual(response["intent"], "simular")
        self.assertGreater(response["data"]["results"]["completed"], 0)
        self.assertIsNotNone(response["data"]["run_id"])

        response = services.process_command("consultar resultados")
        self.assertEqual(response["intent"], "resultados")
        self.assertIn("tareas", response["reply"])

    def test_orden_no_reconocida_no_modifica_nada(self):
        before = (Worker.objects.count(), Station.objects.count(), SimulationRun.objects.count())
        response = services.process_command("frase sin sentido 12345")
        self.assertEqual(response["intent"], "no_reconocido")
        self.assertEqual(before, (Worker.objects.count(), Station.objects.count(), SimulationRun.objects.count()))

    def test_guardar_escenario_por_voz_o_texto(self):
        response = services.process_command("guardar escenario alternativa a")
        self.assertEqual(response["intent"], "guardar_escenario")
        scenario = Scenario.objects.get(slug="alternativa_a")
        self.assertEqual(len(scenario.config["stations"]), 3)


class MCPToolTest(TestCase):
    def test_herramientas_mcp_devuelven_resultados_reales(self):
        from mcp_server import server as mcp_server

        before = Worker.objects.count()
        configured = mcp_server.tool_configurar_modelo(
            {"workers": [{"action": "create", "name": "MCP", "skill_level": 2}]}
        )
        self.assertFalse(configured.is_error)
        self.assertEqual(Worker.objects.count(), before + 1)

        executed = mcp_server.tool_ejecutar_simulacion(
            {"duration_minutes": 240, "scenario": "inicial"}
        )
        self.assertFalse(executed.is_error)
        payload = json.loads(executed.content[0].text)
        self.assertGreater(payload["results"]["completed"], 0)
        self.assertIsNotNone(payload["run_id"])

        queried = mcp_server.tool_consultar_resultados({"scenario": "inicial", "limit": 3})
        self.assertFalse(queried.is_error)
        query_payload = json.loads(queried.content[0].text)
        self.assertGreaterEqual(query_payload["count"], 1)

        validated = mcp_server.tool_validar_modelo({})
        self.assertFalse(validated.is_error)
        self.assertTrue(json.loads(validated.content[0].text)["ok"])

    def test_configurar_modelo_rechaza_salir_de_limites(self):
        from mcp_server import server as mcp_server

        result = mcp_server.tool_configurar_modelo(
            {"stations": [
                {"action": "delete", "id": Station.objects.first().id},
                {"action": "delete", "id": Station.objects.last().id},
            ]}
        )
        self.assertTrue(result.is_error)
        self.assertEqual(Station.objects.count(), 3)

    def test_configurar_modelo_valida_rangos_del_modelo(self):
        from mcp_server import server as mcp_server

        result = mcp_server.tool_configurar_modelo(
            {"stations": [{"action": "create", "name": "Fuera de rango", "capacity": 9}]}
        )
        self.assertTrue(result.is_error)
        self.assertEqual(Station.objects.count(), 3)
        self.assertFalse(Station.objects.filter(name="Fuera de rango").exists())

    def test_listado_de_herramientas(self):
        from mcp_server.server import TOOLS

        names = {tool.name for tool in TOOLS}
        self.assertIn("configurar_modelo", names)
        self.assertIn("ejecutar_simulacion", names)


class WebViewsTest(TestCase):
    def setUp(self):
        self.client = Client()

    def test_health_endpoint(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_paginas_principales_cargan(self):
        for url in (
            reverse("dashboard"),
            reverse("builder"),
            reverse("simulation"),
            reverse("scenarios"),
            reverse("validation"),
            reverse("assistant"),
        ):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)

    def test_asignacion_por_json(self):
        worker = Worker.objects.first()
        station = Station.objects.last()
        response = self.client.post(
            reverse("assign_worker"),
            data=json.dumps({"worker_id": worker.id, "station_id": station.id}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        worker.refresh_from_db()
        self.assertEqual(worker.station_id, station.id)

    def test_alta_y_baja_de_trabajadores(self):
        response = self.client.post(
            reverse("worker_create"),
            {"name": "Web", "skill_level": 2, "cost_per_hour": 25, "active": "on"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Worker.objects.filter(name="Web").exists())
        worker = Worker.objects.get(name="Web")
        response = self.client.post(reverse("worker_delete", args=[worker.id]))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Worker.objects.filter(name="Web").exists())

    def test_limite_de_estaciones_en_la_web(self):
        self.client.post(
            reverse("station_create"),
            {
                "name": "Extra1", "order": 3, "process_time_minutes": 5,
                "capacity": 1, "arrival_interval_minutes": 8, "active": "on",
            },
        )
        self.assertEqual(Station.objects.count(), 4)
        response = self.client.post(
            reverse("station_create"),
            {
                "name": "Extra2", "order": 4, "process_time_minutes": 5,
                "capacity": 1, "arrival_interval_minutes": 8, "active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Station.objects.count(), 5)
        response = self.client.post(
            reverse("station_create"),
            {
                "name": "Extra3", "order": 5, "process_time_minutes": 5,
                "capacity": 1, "arrival_interval_minutes": 8, "active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Station.objects.count(), 6)
        response = self.client.post(
            reverse("station_create"),
            {
                "name": "Extra4", "order": 6, "process_time_minutes": 5,
                "capacity": 1, "arrival_interval_minutes": 8, "active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Station.objects.count(), 6)
        self.assertFalse(Station.objects.filter(name="Extra4").exists())

    def test_endpoint_del_asistente(self):
        response = self.client.post(
            reverse("assistant_command"),
            data=json.dumps({"text": "ayuda"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["intent"], "ayuda")
