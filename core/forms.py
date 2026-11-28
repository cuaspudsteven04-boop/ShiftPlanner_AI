from django import forms

from .models import Station, Worker


class StyledFormMixin:
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class WorkerForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Worker
        fields = ["name", "skill_level", "cost_per_hour", "station", "active"]
        labels = {
            "name": "Nombre",
            "skill_level": "Nivel (1 a 3)",
            "cost_per_hour": "Coste por hora",
            "station": "Estación asignada",
            "active": "Activo",
        }


class StationForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Station
        fields = [
            "name",
            "order",
            "process_time_minutes",
            "capacity",
            "arrival_interval_minutes",
            "active",
        ]
        labels = {
            "name": "Nombre",
            "order": "Orden en el tablero",
            "process_time_minutes": "Tiempo base por tarea (min)",
            "capacity": "Capacidad máxima",
            "arrival_interval_minutes": "Intervalo medio de llegada (min)",
            "active": "Activa",
        }
