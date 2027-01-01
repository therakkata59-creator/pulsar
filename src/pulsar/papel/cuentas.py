# Escrito por Matías Hernán
"""Los números del paper de hipertrofia, sacados de las mismas reglas que usa Pulsar.

``values()`` da los que van en el texto y ``example()``, ``climb()`` y ``worked()`` los ejemplos: una semana armada por el motor para una persona inventada y
sus 13 semanas de press. Nadie real sale aquí. ``rules()`` es la huella de todo eso: si cambia una regla, cambia la huella y el PDF quedó viejo."""

from __future__ import annotations

import hashlib
import json
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .. import avance, db, dosis, gym, musculos, programa, progresion
from ..formats import fmt

START = date(2026, 1, 5)
LIFT = "Press de pecho en máquina"
SESSIONS = 26  # 13 semanas, dos veces por semana
GOOD_DAYS = (0, 0.3, -0.4, 0.2, 0.4, -0.3, 0.1, -0.5, 0.3, 0.2)  # lo que cambia la fuerza de un día a otro, en kilos


def span(pair: tuple[int, int]) -> str:
    return f"{pair[0]}–{pair[1]}"


def values() -> dict[str, str]:
    """Lo que el texto dice de Pulsar, con el nombre que lleva en hipertrofia.tex."""
    base = {k: programa.base_sets("pecho", k) for k in programa.LEVELS}
    reps, big, small = programa.REPS["musculo"], programa.COMPOUND, programa.SINGLE
    s = programa.Settings()
    pct = lambda x: fmt(x * 100, 0)  # noqa: E731
    return {
        "meta_nuevo": fmt(base["principiante"], 0), "meta_medio": fmt(base["intermedio"], 0), "meta_avanzado": fmt(base["avanzado"], 0),
        "meta_aparte": fmt(gym.TARGETS["pantorrillas"], 0), "foco": pct(avance.FOCUS_MORE - 1), "tope_semana": fmt(dosis.WEEK_MAX, 0),
        "sesion_buena": fmt(dosis.GOOD, 0), "sesion_max": fmt(gym.SESSION_MAX, 0), "min_series": str(programa.MIN_SETS), "max_series": str(programa.MAX_SETS),
        "suma_musculo": str(dosis.PER_MUSCLE), "suma_sesion": str(dosis.PER_SESSION),
        "reps_grandes": span(reps[big]), "reps_chicos": span(reps[small]), "base_grandes": str(reps[big][0]), "tope_grandes": str(reps[big][1]),
        "rango_min": str(programa.OWN_RANGE[0]), "rango_max": str(programa.OWN_RANGE[1]),
        "ejercicios_40": str(programa.SLOTS[40]), "ejercicios_60": str(programa.SLOTS[60]), "ejercicios_70": str(programa.SLOTS[70]), "ejercicios_80": str(programa.SLOTS[80]),
        "serie_s": str(programa.SET_S), "cambio_s": str(programa.SETUP_S), "semanas_ejercicio": str(programa.BLOCK_WEEKS),
        "descanso_grande": fmt(programa._pace(big, s) / 60, 0), "descanso_chico": fmt(programa._pace(small, s) / 60, 0),
        "descanso_corto_grande": fmt(programa._paced(180, programa.Settings(rest="corto")) / 60, 0),
        "descanso_corto_chico": fmt(programa._paced(120, programa.Settings(rest="corto")) / 60, 1),
        "dura": fmt(gym.HARD_RPE, 0), "dura_reserva": fmt(10 - gym.HARD_RPE, 0), "reserva": fmt(progresion.TARGET_RIR, 0),
        "sube_max": pct(progresion.MAX_RISE), "salto_grande": pct(progresion.BIG_STEP), "reps_extra": str(progresion.EXTRA_REPS), "reps_reintento": str(progresion.RETRY_REPS),
        "tope_tiempo": f"{progresion.HOLD_MAX // 60}:{progresion.HOLD_MAX % 60:02d}", "revision_semanas": str(avance.REVIEW_WEEKS),
        "sesiones_pegado": str(progresion.STALL), "baja_alerta": pct(1 - progresion.DROP_ALERT), "pausa_semanas": str(progresion.BREAK_DAYS // 7), "series_mantiene": str(progresion.KEPT_SETS),
        "tendencia_semanas": str(progresion.TREND_WEEKS), "tendencia_cambio": fmt(progresion.STRENGTH_STEP, 1), "prueba_series": fmt(avance.STEP, 0),
        "piso_ceder": fmt(avance.LOWEST, 0), "descarga_peso": pct(1 - progresion.LIGHT),
        "dias_descanso": str(musculos.REST_DAYS), "dias_fallo": str(musculos.REST_FAILURE),
    }


def example() -> dict[str, Any]:
    """La semana que arma Pulsar para una persona inventada: 4 días, 60 minutos, de 1 a 3 años entrenando y con todo el equipo."""
    s = programa.Settings(days=4, goal="musculo", level="intermedio", minutes=60, split="torso-pierna")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        conn = db.connect(Path(folder) / "ejemplo.db")
        try:
            p = programa._programs(programa.create(conn, [s], START), START)[0]
        finally:
            conn.close()
    counts = programa.allocate(p)
    week = programa.weekly(p, counts)
    return {
        "dias": [{"nombre": name, "minutos": round(programa._seconds(day, sets, s) / 60),
                  "ejercicios": [[n, x.chosen.name, span(programa.REPS[s.goal][x.work]), x.work == programa.COMPOUND] for x, n in zip(day, sets)]}
                 for name, day, sets in zip(p.names, p.routines, counts)],
        "semana": [[gym.GROUP_LABELS[g], week.get(g, 0.0), p.goal(g)] for g in avance.MAIN],
    }


def climb() -> list[dict[str, Any]]:
    """Una persona inventada hace press dos veces por semana y Pulsar le pone el peso. Su fuerza sube de a poco, con días buenos y malos; se queda
    a una repetición o más del fallo y nunca pasa del tope de su rango. El peso y las metas de cada sesión salen de progresion.py."""
    done: list[gym.GymWorkout] = []
    out: list[dict[str, Any]] = []
    weight, goals, action = 50.0, [(12, 12)] * 3, "inicio"
    for i in range(SESSIONS):
        day = START + timedelta(days=7 * (i // 2) + 3 * (i % 2))
        strength = 66.0 + 0.7 * i + GOOD_DAYS[i % len(GOOD_DAYS)]
        if done:
            plan = progresion.plans(done, day, only=progresion.routine_key("Torso A"), aims={gym.plain(LIFT): programa.REPS["musculo"][programa.COMPOUND]},
                                    goals={"pecho": 0.0})[0].exercises[0]
            weight, goals, action = float(plan.weight or 0.0), [x.reps or (0, 0) for x in plan.series][:3], plan.action
        sets, reps = [], []
        for k, (_, top) in enumerate(goals):
            can = progresion.reps_at(strength * (1 - 0.012 * k), weight, 0.0)  # las que haría hasta el fallo
            n = max(min(int(can - 1), top), 1)
            rpe = max(min(round((10 - (can - n)) * 2) / 2, 10.0), 6.0)
            reps.append(n)
            sets.append(gym.GymSet(LIFT, "chest", ("triceps", "shoulders"), "normal", weight, float(n), None, None, rpe, "machine", "weight_reps"))
        start = datetime(day.year, day.month, day.day, 18)
        done.append(gym.GymWorkout(f"s{i}", "Torso A", day.isoformat(), start, start + timedelta(hours=1), "pulsar", tuple(sets)))
        out.append({"sesion": i + 1, "dia": (day - START).days, "kg": weight, "reps": reps, "rpe": [x.rpe for x in sets], "sube": action == "sube",
                    "rm": progresion.session_best(sets, 8.5)})
    return out


def worked(steps: list[dict[str, Any]]) -> dict[str, str]:
    """La cuenta de la primera subida de ese ejemplo, paso a paso."""
    at = next(i for i, x in enumerate(steps) if x["sube"])
    before, after = steps[at - 1], steps[at]
    low = programa.REPS["musculo"][programa.COMPOUND][0]
    best = max(zip(before["reps"], before["rpe"]), key=lambda x: x[0] + 10 - x[1])
    exact = progresion.weight_for(before["rm"], low + 1)
    points = [(START + timedelta(days=x["dia"]), x["rm"]) for x in steps]
    return {
        "ej_sesion": str(before["sesion"]), "ej_kg": fmt(before["kg"], 0), "ej_reps": str(best[0]), "ej_rpe": fmt(best[1], 1), "ej_reserva": fmt(10 - best[1], 1),
        "ej_rm": fmt(before["rm"], 1), "ej_meta": str(low + 1), "ej_exacto": fmt(exact, 1), "ej_nuevo": fmt(after["kg"], 0),
        "ej_subida": fmt((after["kg"] / before["kg"] - 1) * 100, 0), "ej_subidas": str(sum(x["sube"] for x in steps)),
        "ej_tendencia": fmt(progresion.trend(points) or 0.0, 0), "ej_inicio": fmt(steps[0]["kg"], 0), "ej_final": fmt(steps[-1]["kg"], 0), "ej_sesiones": str(len(steps)),
    }


def everything() -> dict[str, Any]:
    steps = climb()
    return {"valores": values() | worked(steps), "semana": example(), "subida": steps}


def rules(data: dict[str, Any] | None = None) -> str:
    """La huella de las reglas que cuenta el paper."""
    text = json.dumps(data or everything(), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
