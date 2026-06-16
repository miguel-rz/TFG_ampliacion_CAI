# TFG — Ampliación CAI: Patrón PEP (Planificador-Ejecutor-Perceptor)

Implementación del Trabajo de Fin de Grado sobre la ampliación del framework [CAI](https://github.com/aliasrobotics/cai) mediante un patrón de orquestación autónoma de agentes para pentesting.

## Descripción

Este repositorio contiene la implementación original desarrollada como TFG, integrada sobre el framework CAI. El núcleo de la aportación es el **patrón PEP** (*Planificador-Ejecutor-Perceptor*): un bucle autónomo de tres agentes LLM que, dado un objetivo de seguridad y un agente actuador, planifica, ejecuta y percibe iterativamente hasta alcanzar el objetivo o agotar el límite de ciclos.

```
┌─────────────────────────────────────────────────────┐
│                    Bucle PEP                        │
│                                                     │
│   Planificador ──► Ejecutor (actuador CAI) ──►     │
│        ▲                                  │         │
│        └────────── Perceptor ◄────────────┘         │
└─────────────────────────────────────────────────────┘
```

- **Planificador**: Razona sobre el árbol de tareas y emite una directiva (EXECUTE / DECOMPOSE / BACKTRACK / REFINE / COMPLETE / WAIT).
- **Ejecutor**: Cualquier agente CAI con herramientas (red teamer, web pentester…).
- **Perceptor**: Analiza la salida del ejecutor y clasifica el resultado (SUCCESS / PARTIAL / FAILED / NEEDS\_DECOMPOSITION).

## Estructura

```
TFG_ampliacion_CAI/
├── run_pep_TFG.py                      # Script de lanzamiento manual
├── agents/
│   ├── meta/
│   │   ├── planner_TFG.py              # Agente Planificador + modelos Pydantic
│   │   └── perceptor_TFG.py            # Agente Perceptor + PerceptionResult
│   └── patterns/
│       └── pep_TFG.py                  # Orquestador principal del bucle PEP
├── prompts/
│   ├── system_planner_TFG.md           # Prompt de sistema del Planificador
│   └── system_perceptor_TFG.md         # Prompt de sistema del Perceptor
└── tools/
    ├── exploitation/
    │   └── sqlmap_TFG.py               # Herramienta sqlmap integrada en CAI
    └── task_tree_TFG/
        ├── node_TFG.py                 # TaskNode y TaskStatus
        ├── tree_TFG.py                 # TaskTree (BFS, marcado, backtrack)
        ├── metrics_TFG.py              # PEPMetrics (tasa de bucle, backtracks…)
        ├── debug_TFG.py                # PEPDebugger (log de eventos por ciclo)
        └── _tests_TFG.py              # Tests unitarios
```

## Componentes principales

### `tools/task_tree_TFG/`

Árbol de tareas jerárquico que actúa como memoria compartida entre ciclos:

| Módulo | Responsabilidad |
|---|---|
| `node_TFG.py` | `TaskNode` con estado, hallazgos, métricas y cadena de éxito |
| `tree_TFG.py` | `TaskTree`: inserción, BFS, propagación de hallazgos al padre, backtrack |
| `metrics_TFG.py` | `PEPMetrics`: contadores de ciclos, tokens, tasa de bucle y backtracks |
| `debug_TFG.py` | `PEPDebugger`: log estructurado de eventos (JSON) por ciclo |

### `agents/meta/`

| Módulo | Responsabilidad |
|---|---|
| `planner_TFG.py` | `PlannerDirective` (Pydantic), parser de JSON con `<think>` strips, `create_planner_agent_TFG` |
| `perceptor_TFG.py` | `PerceptionResult` (Pydantic), `create_perceptor_agent_TFG` |

### `agents/patterns/pep_TFG.py`

Función principal `run_pep_TFG(target, objective, actuator_agent)` que implementa el bucle completo con:
- Limpieza de historial del LLM entre ciclos (evita contaminación de contexto).
- Reintentos automáticos en caso de JSON inválido (hasta 3 intentos).
- Detección temprana de flags antes del paso de percepción.
- Política explícita: `NEEDS_DECOMPOSITION` solo lo puede emitir el Planificador.

### `tools/exploitation/sqlmap_TFG.py`

Wrapper de `sqlmap` adaptado como herramienta CAI, con soporte para inyección SQL clásica, blind y extracción de datos.

## Requisitos

- Python 3.12+
- Framework [CAI](https://github.com/aliasrobotics/cai) instalado en el entorno virtual (`cai_env/`)
- Variables de entorno para los modelos LLM:

```bash
PLANNER_MODEL=deepseek-r1:70b     # Modelo del Planificador (default)
PERCEPTOR_MODEL=deepseek-r1:32b   # Modelo del Perceptor   (default)
CAI_MODEL=qwen2.5:72b             # Modelo del Ejecutor    (default)
ALIAS_API_KEY=<tu-api-key>        # API key del servidor LLM
```

## Uso rápido

```bash
source cai_env/bin/activate
# Editar TARGET y OBJECTIVE en run_pep_TFG.py
python run_pep_TFG.py
```

O desde código Python:

```python
import asyncio
from cai.agents.patterns.pep_TFG import run_pep_TFG
from cai.agents.red_teamer import redteam_agent

result = asyncio.run(run_pep_TFG(
    target="http://192.168.1.10:8080",
    objective="Obtén las credenciales de administrador",
    actuator_agent=redteam_agent,
    max_cycles=30,
))
print(result.tree.to_context_str())
```

## Contexto académico

Este código forma parte del TFG *"Ampliación del framework CAI mediante orquestación autónoma de agentes para pentesting"*, desarrollado sobre el framework open-source [CAI (Cybersecurity AI)](https://github.com/aliasrobotics/cai) de Alias Robotics.
