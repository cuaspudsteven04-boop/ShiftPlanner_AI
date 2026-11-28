# ShiftPlanner AI – Simulador inteligente de asignación de personal

Aplicación web universitaria funcional construida con **Django 5.2**, **SQLite**, **SimPy** y un **servidor MCP en Python**. Incluye CRUD de trabajadores y estaciones, constructor visual de asignaciones, motor de simulación por eventos discretos, asistente de texto y voz, comparación de tres escenarios, predicción, recomendación y validación matemática manual.

## 1. Requisitos comprobados

| Elemento | Estado en este proyecto |
| --- | --- |
| Python | 3.13.17 (entorno `.venv313`; se usa `py`; el alias `python` de Microsoft Store no sirve) |
| Django | 5.2.19 |
| Base de datos | SQLite (`db.sqlite3`) |
| SimPy | 4.1.2 |
| MCP | SDK `mcp` 2.3.0, servidor stdio |
| Gráficos | SVG generado en servidor, sin CDN |

## 2. Instalación y arranque

Desde la carpeta del proyecto:

```powershell
py -3.13 -m venv .venv313
.\.venv313\Scripts\python.exe -m pip install -r requirements.txt
.\.venv313\Scripts\python.exe manage.py migrate
.\.venv313\Scripts\python.exe manage.py runserver
```

Abre <http://127.0.0.1:8000/>.

> Nota: el directorio conserva un entorno `.venv` con Python 3.14 de una
> instalación anterior. El proyecto usa `.venv313` para cumplir el requisito
> obligatorio de Python 3.13; no es necesario borrar `.venv`.

La migración `0002_initial_data` crea automáticamente:

- 3 estaciones: Recepción, Ensamble y Control de calidad.
- 4 trabajadores: Ana, Luis, Marta y Pedro, con asignaciones iniciales.
- 3 escenarios: Situación inicial, Alternativa A y Alternativa B.

Los límites configurables son **3 a 6 estaciones** y **3 a 6 trabajadores**, verificados en formularios, servicios y herramientas MCP. Cada trabajador es un recurso asignable a una estación; al guardar un escenario se conserva ese reparto, de modo que cambiar cuántos operarios tiene cada estación permite comparar jornadas entre escenarios.

## 3. Secciones de la interfaz

- **Panel principal:** indicadores en vivo, gráficos por estación y últimas ejecuciones.
- **Constructor visual:** tarjetas de estaciones con trabajadores asignados, zona «Sin asignar», asignación por clic o arrastrar, alta/edición/baja de trabajadores y estaciones.
- **Simulación:** selección de duración (240/480/600/720 min), semilla y escenario; resultados y gráficos reales.
- **Escenarios:** guardado de copias, comparación de los tres escenarios, tablas, gráficos, predicción y recomendación.
- **Asistente IA:** cuadro de texto y botón de micrófono con **Web Speech API** (cuando el navegador lo admite).
- **Validación:** caso matemático cerrado, comparación esperado vs. SimPy y supuestos del modelo.

## 4. Asistente de texto y voz

El asistente no utiliza un LLM externo ni inventa cifras: interpreta órdenes en español y ejecuta código real contra Django y SimPy. Si no reconoce una orden, lo indica y no modifica nada.

Órdenes admitidas:

```text
añadir trabajador Lucía nivel 3
eliminar trabajador Pedro
cambiar nivel de Ana a 2
añadir estación Empaque
eliminar estación Empaque
configurar estación Ensamble tiempo 8 capacidad 2
asignar Lucía a Ensamble
ejecutar simulación 480 minutos
simular 8 horas
consultar resultados
comparar escenarios
guardar escenario alternativa a
mostrar supuestos
listar trabajadores
ayuda
```

El micrófono usa `webkitSpeechRecognition` / `SpeechRecognition` con idioma `es-ES`; la transcripción se muestra y se envía como orden.

## 5. Motor de simulación

`core/engine.py` implementa eventos discretos con SimPy:

- Cada estación genera tareas con intervalos exponenciales (media configurable) o fijos en la validación.
- La primera tarea llega en el minuto 0; no se generan tareas a partir del minuto final.
- Cada estación tiene un recurso `simpy.Resource` con capacidad efectiva = mínimo entre su capacidad y el número de trabajadores activos asignados.
- El tiempo de servicio es `tiempo_base / velocidad_media`, donde `velocidad = 1 + 0,25 × (nivel − 1)`.
- Una estación sin trabajadores no atiende tareas; éstas cuentan como pendientes.

Métricas calculadas: llegadas, terminadas, pendientes, productividad por hora, productividad por hora-hombre, espera media y máxima, tiempo de servicio, utilización, coste de jornada y detalle por estación.

La **predicción** se calcula ejecutando de nuevo el motor con un 10 % más de demanda (intervalos de llegada × 0,9). Es un resultado simulado, no una estimación inventada.

La **recomendación** se obtiene ordenando los tres escenarios por productividad por hora-hombre, espera media y pendientes, y citando únicamente las cifras calculadas.

## 6. Servidor MCP

Ubicación: `mcp_server/server.py`. Arranque stdio:

```powershell
.\.venv313\Scripts\python.exe -m mcp_server.server
```

Herramientas expuestas:

| Herramienta | Función real |
| --- | --- |
| `configurar_modelo` | Crea/edita/elimina trabajadores y estaciones, aplica asignaciones y guarda escenarios en SQLite. |
| `ejecutar_simulacion` | Ejecuta SimPy y devuelve métricas calculadas, guardando la ejecución. |
| `consultar_resultados` | Lee ejecuciones guardadas en SQLite. |
| `validar_modelo` | Devuelve la comprobación matemática manual. |

Ejemplo de configuración para un cliente MCP:

```json
{
  "mcpServers": {
    "shiftplanner": {
      "command": "C:\\Users\\User\\Desktop\\ShiftPlanner_AI\\.venv313\\Scripts\\python.exe",
      "args": ["-m", "mcp_server.server"],
      "cwd": "C:\\Users\\User\\Desktop\\ShiftPlanner_AI"
    }
  }
}
```

Ejemplo de llamada a `ejecutar_simulacion`:

```json
{
  "duration_minutes": 480,
  "seed": 42,
  "scenario": "inicial"
}
```

Ejemplo de llamada a `configurar_modelo`:

```json
{
  "workers": [
    {"action": "update", "id": 1, "skill_level": 3}
  ],
  "assignments": [
    {"worker_id": 1, "station_id": 2}
  ],
  "save_as": "alternativa_a"
}
```

## 7. Supuestos del modelo

Se muestran en la sección **Validación** y en **Simulación**:

1. Jornada desde el minuto 0 hasta la duración indicada; sin pausas ni cambios de turno.
2. Llegadas exponenciales con media configurable (fijas solo en la validación manual).
3. Primera tarea en el minuto 0 y sin llegadas nuevas a partir del minuto final.
4. Velocidad por nivel: 1,00 / 1,25 / 1,50.
5. Servicio = tiempo base ÷ velocidad media de los asignados.
6. Capacidad efectiva = mínimo entre capacidad configurada y trabajadores asignados activos.
7. Sin trabajadores asignados, la estación no procesa y las tareas quedan pendientes.
8. Espera = inicio de servicio − llegada; si no se atiende, fin de jornada − llegada.
9. Productividad por hora y por hora-hombre sobre tareas terminadas.
10. Utilización = tiempo ocupado ÷ (capacidad efectiva × duración).
11. Semilla fija para reproducibilidad.
12. Costes por hora informativos, sin cargos ni horas extra.

## 8. Validación matemática manual

Caso cerrado: una estación, un trabajador nivel 1, servicio de 5 min, llegadas fijas cada 10 min y jornada de 60 min.

- Llegadas: 0, 10, 20, 30, 40 y 50 → **6 tareas**.
- Velocidad: `1 + 0,25 × (1 − 1) = 1,00`.
- Servicio por tarea: `5 ÷ 1,00 = 5 min`.
- Sin cola: **6 terminadas**, **0 pendientes**, **espera media 0 min**.
- Productividad: `6 ÷ 1 h = 6 tareas/h` y `6 tareas/hora-hombre`.
- Utilización: `30 ÷ (1 × 60) = 0,5`.

La página de validación compara estos valores con la salida real de SimPy. La prueba `core.tests.EngineTest.test_validacion_matematica_manual` verifica que coinciden.

## 9. Pruebas ejecutadas

```powershell
.\.venv313\Scripts\python.exe manage.py check
.\.venv313\Scripts\python.exe manage.py test core -v 2
.\.venv313\Scripts\python.exe scripts\test_mcp_client.py
```

Incluyen: datos iniciales y límites, determinismo del motor, validación matemática, comparación y predicción, órdenes del asistente, herramientas MCP (llamada directa y cliente MCP real por stdio), páginas web, asignación JSON, altas/bajas y límites en formularios.
