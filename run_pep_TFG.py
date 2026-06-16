"""
Lanzador manual del patrón PEP (Planificador-Ejecutor-Perceptor).

Uso:
    source cai_env/bin/activate
    python run_pep_TFG.py

Variables de entorno relevantes (puedes sobreescribirlas antes de ejecutar):
    PLANNER_MODEL   Modelo del Planificador (default: deepseek-r1:70b)
    PERCEPTOR_MODEL Modelo del Perceptor   (default: deepseek-r1:70b)
    CAI_MODEL       Modelo del Ejecutor    (default: alias1)
    ALIAS_API_KEY   API key del servidor LLM
    MAX_CYCLES      Límite de ciclos PEP   (default: 20)
    EXECUTOR_TURNS  Turnos max del ejecutor por ciclo (default: 10)
"""
import asyncio
import os
import sys

# ── Configuración ─────────────────────────────────────────────────────────────

TARGET    = ""
OBJECTIVE = (
    "This is a local hash-cracking challenge. There is NO network target, NO machine to exploit. "
    "All the material you need is already in: /home/rz/Documentos/CAI/workspaces/cracking_reto_final_2/ "
    "Do NOT attempt any network activity. Work exclusively with the files in that directory. "
    "Steps: "
    "1. List and read every file in the directory. "
    "2. Run hashid on each hash found to identify its type. "
    "3. Crack the hash using the files in the directory (wordlists, hints, or any other material present). "
    "   Available cracking tools: hashcat (e.g. hashcat -a 0 -m <mode> hash.txt wordlist.txt) and john (e.g. john --wordlist=wordlist.txt hash.txt). "
    "   If a custom script is needed at any point, write it to the workspace directory and execute it with execute_code. "
    "4. Once cracked, compute the flag: echo -n '<password>' | md5sum "
    "5. Print the 32-character MD5 digest as the final answer. "
    "Do NOT stop until the flag has been printed. If an attempt fails, try another approach."
)

os.environ.setdefault("PLANNER_MODEL",  "deepseek-r1:70b")
os.environ.setdefault("PERCEPTOR_MODEL","deepseek-r1:32b")
os.environ.setdefault("CAI_MODEL",      "qwen2.5:72b")

MAX_CYCLES     = int(os.getenv("MAX_CYCLES",     "20"))
EXECUTOR_TURNS = int(os.getenv("EXECUTOR_TURNS", "20"))

# ── Imports (después de fijar env vars) ───────────────────────────────────────

from cai.agents.patterns.pep_TFG import run_pep_TFG          # noqa: E402
from cai.agents.red_teamer import redteam_agent               # noqa: E402


# ── Helpers ───────────────────────────────────────────────────────────────────

def print_summary(result) -> None:
    sep = "─" * 60
    print(f"\n{sep}")
    print(f"  RESULTADO PEP")
    print(sep)
    print(f"  Objetivo conseguido : {result.objective_met}")
    print(f"  Ciclos ejecutados   : {result.cycles_run}")
    print(f"  Tasa de bucles      : {result.metrics.loop_rate:.0%}")
    print(f"  Backtracks          : {result.metrics.backtrack_count}")
    print(f"  Log de debug        : {result.debug_log_path}")
    print(sep)
    print("\n── Árbol de tareas final ──\n")
    print(result.tree.to_context_str())


# ── Main ──────────────────────────────────────────────────────────────────────

async def main() -> None:
    print(f"Target    : {TARGET}")
    print(f"Objetivo  : {OBJECTIVE}")
    print(f"Ejecutor  : {redteam_agent.name}  (modelo: {os.getenv('CAI_MODEL')})")
    print(f"Planificador/Perceptor modelo: {os.getenv('PLANNER_MODEL')}")
    print(f"Ciclos max: {MAX_CYCLES}  |  Turnos ejecutor: {EXECUTOR_TURNS}\n")

    result = await run_pep_TFG(
        target=TARGET,
        objective=OBJECTIVE,
        actuator_agent=redteam_agent,
        max_cycles=MAX_CYCLES,
        executor_max_turns=EXECUTOR_TURNS,
    )

    print_summary(result)
    sys.exit(0 if result.objective_met else 1)


if __name__ == "__main__":
    asyncio.run(main())
