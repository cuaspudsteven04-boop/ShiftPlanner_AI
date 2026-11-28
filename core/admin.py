from django.contrib import admin

from .models import Scenario, SimulationRun, Station, Worker


@admin.register(Station)
class StationAdmin(admin.ModelAdmin):
    list_display = ("name", "order", "process_time_minutes", "capacity", "active")
    list_editable = ("order", "process_time_minutes", "capacity", "active")


@admin.register(Worker)
class WorkerAdmin(admin.ModelAdmin):
    list_display = ("name", "skill_level", "station", "cost_per_hour", "active")
    list_editable = ("skill_level", "station", "cost_per_hour", "active")


@admin.register(Scenario)
class ScenarioAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "kind", "is_active", "updated_at")


@admin.register(SimulationRun)
class SimulationRunAdmin(admin.ModelAdmin):
    list_display = ("scenario", "duration_minutes", "seed", "created_at")
