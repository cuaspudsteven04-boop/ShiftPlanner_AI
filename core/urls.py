from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.health, name="health"),
    path("", views.dashboard, name="dashboard"),
    path("constructor/", views.builder, name="builder"),
    path("constructor/trabajador/nuevo/", views.worker_form, name="worker_create"),
    path("constructor/trabajador/<int:pk>/editar/", views.worker_form, name="worker_edit"),
    path("constructor/trabajador/<int:pk>/eliminar/", views.worker_delete, name="worker_delete"),
    path("constructor/estacion/nueva/", views.station_form, name="station_create"),
    path("constructor/estacion/<int:pk>/editar/", views.station_form, name="station_edit"),
    path("constructor/estacion/<int:pk>/eliminar/", views.station_delete, name="station_delete"),
    path("constructor/asignar/", views.assign_worker, name="assign_worker"),
    path("simulacion/", views.simulation, name="simulation"),
    path("escenarios/", views.scenarios, name="scenarios"),
    path("validacion/", views.validation, name="validation"),
    path("asistente/", views.assistant_page, name="assistant"),
    path("asistente/comando/", views.assistant_command, name="assistant_command"),
]
