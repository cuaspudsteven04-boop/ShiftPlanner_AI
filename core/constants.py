"""Límites y supuestos compartidos por el modelo, la web y el servidor MCP."""

MIN_STATIONS = 3
MAX_STATIONS = 6
MIN_WORKERS = 3
MAX_WORKERS = 6
MIN_SKILL = 1
MAX_SKILL = 3

DEFAULT_DURATION = 480
DEFAULT_SEED = 42

STATION_KINDS = (
    ("inicial", "Situación inicial"),
    ("alternativa_a", "Alternativa A"),
    ("alternativa_b", "Alternativa B"),
    ("custom", "Personalizado"),
)

ASSUMPTIONS = [
    "La jornada se simula desde el minuto 0 hasta la duración indicada; no se modelan pausas ni cambios de turno.",
    "Las tareas llegan a cada estación con intervalos exponenciales de media configurable (o fijos en la validación manual).",
    "La primera tarea de cada estación llega en el minuto 0 y no se generan tareas nuevas a partir del minuto final.",
    "El factor de velocidad de un trabajador es 1 + 0,25 × (nivel − 1): nivel 1 = 1,00; nivel 2 = 1,25; nivel 3 = 1,50.",
    "El tiempo de servicio de una estación es su tiempo_base_minutos ÷ velocidad_media de los trabajadores asignados a esa estación.",
    "La capacidad efectiva de una estación es el menor entre su capacidad configurada y el número de trabajadores activos asignados.",
    "Una estación sin trabajadores asignados no procesa tareas: éstas quedan pendientes y esperan hasta el final de la jornada.",
    "La espera de cada tarea es inicio_de_servicio − llegada; si no se atiende, es fin_de_jornada − llegada.",
    "La productividad por hora es tareas terminadas ÷ horas de jornada; por hora-hombre se divide además entre los trabajadores activos.",
    "La utilización es tiempo de servicio ocupado ÷ (capacidad efectiva × duración de la jornada).",
    "Todas las ejecuciones usan una semilla aleatoria fija para que los resultados sean reproducibles.",
    "Los costes por hora son datos configurables y no incluyen cargos, impuestos ni horas extra.",
]
