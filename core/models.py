"""Modelos de datos de ShiftPlanner AI."""
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .constants import MAX_SKILL, MAX_STATIONS, MIN_SKILL

CANONICAL_SLUGS = ("inicial", "alternativa_a", "alternativa_b")


class Station(models.Model):
    name = models.CharField("nombre", max_length=80)
    order = models.PositiveSmallIntegerField("orden", default=0)
    process_time_minutes = models.PositiveIntegerField(
        "tiempo base por tarea (min)", default=6, validators=[MinValueValidator(1)]
    )
    capacity = models.PositiveSmallIntegerField(
        "capacidad", default=1, validators=[MinValueValidator(1), MaxValueValidator(3)]
    )
    arrival_interval_minutes = models.PositiveIntegerField(
        "intervalo medio de llegada (min)", default=8, validators=[MinValueValidator(1)]
    )
    active = models.BooleanField("activa", default=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "estación de trabajo"
        verbose_name_plural = "estaciones de trabajo"

    def __str__(self):
        return self.name


class Worker(models.Model):
    name = models.CharField("nombre", max_length=80)
    skill_level = models.PositiveSmallIntegerField(
        "nivel", default=1, validators=[MinValueValidator(MIN_SKILL), MaxValueValidator(MAX_SKILL)]
    )
    cost_per_hour = models.DecimalField(
        "coste por hora", max_digits=8, decimal_places=2, default=20
    )
    active = models.BooleanField("activo", default=True)
    station = models.ForeignKey(
        Station,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="workers",
        verbose_name="estación asignada",
    )

    class Meta:
        ordering = ["id"]
        verbose_name = "trabajador"
        verbose_name_plural = "trabajadores"

    def __str__(self):
        return self.name

    @property
    def speed_factor(self):
        return 1 + 0.25 * (int(self.skill_level) - 1)


class Scenario(models.Model):
    name = models.CharField("nombre", max_length=100)
    slug = models.SlugField("identificador", max_length=50, unique=True)
    kind = models.CharField("tipo", max_length=20, choices=[
        ("inicial", "Situación inicial"),
        ("alternativa_a", "Alternativa A"),
        ("alternativa_b", "Alternativa B"),
        ("custom", "Personalizado"),
    ], default="custom")
    description = models.TextField("descripción", blank=True)
    config = models.JSONField("configuración", default=dict)
    is_active = models.BooleanField("activo", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        verbose_name = "escenario"
        verbose_name_plural = "escenarios"

    def __str__(self):
        return self.name


class SimulationRun(models.Model):
    scenario = models.ForeignKey(
        Scenario, on_delete=models.CASCADE, related_name="runs", verbose_name="escenario"
    )
    duration_minutes = models.PositiveIntegerField("duración (min)")
    seed = models.PositiveIntegerField("semilla", default=42)
    results = models.JSONField("resultados", default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        verbose_name = "ejecución de simulación"
        verbose_name_plural = "ejecuciones de simulación"

    def __str__(self):
        return f"{self.scenario.name} · {self.duration_minutes} min"
