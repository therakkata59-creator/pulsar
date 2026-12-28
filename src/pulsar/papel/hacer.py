# Escrito por Matías Hernán
"""Arma el PDF de cada paper y sus páginas como imagen, y los deja en web/papel.

    python -m pulsar.papel.hacer                 (los tres)
    python -m pulsar.papel.hacer trote           (solo ese)

Necesita LaTeX (pdflatex) y pdftoppm, que vienen con MiKTeX o TeX Live, y Pillow para achicar las imágenes. Solo se usa al cambiar el texto o una regla:
Pulsar no lo necesita para funcionar."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import cuentas, hipertrofia, lesiones, trote
from .comun import esc

HERE = Path(__file__).parent
OUT = HERE.parent / "web" / "papel"
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
DPI = 200


@dataclass(frozen=True)
class Paper:
    version: str
    checked: int  # los estudios de ese tema que se revisaron uno por uno en diciembre de 2026; 0: el texto no da la cuenta
    data: Callable[[], dict[str, Any]]  # los números, desde el código
    numbers: Callable[[Mapping[str, Any]], dict[str, str]]
    pieces: Callable[[Mapping[str, Any], dict[str, str]], dict[str, str]]


PAPERS = {
    "hipertrofia": Paper("1.2", 87, cuentas.everything, hipertrofia.numbers, hipertrofia.pieces),
    "trote": Paper("1.3", 79, trote.everything, trote.numbers, trote.pieces),
    "lesiones": Paper("1.0", 0, lesiones.everything, lesiones.numbers, lesiones.pieces),
}


# ------------------------------------------------------------------ las referencias


def references(order: list[str], partial: set[str]) -> str:
    """Las referencias en el orden en que se citan, con sus títulos originales (referencias.json, sacado de PubMed y Crossref)."""
    known = json.loads((HERE / "referencias.json").read_text(encoding="utf-8"))
    out = []
    for key in order:
        x = known[key]
        who = ", ".join(x["a"][:3]) + (", et al" if len(x["a"]) > 3 else "")
        number = f"({x['i']})" if x.get("i") else ""
        place = esc(f" {x['y']};{x['v']}{number}" + (f":{x['p']}" if x.get("p") else "") + ".") if x.get("v") else f" {x['y']}, publicado en línea." if x.get("y") else ""
        link = f"https://doi.org/{x['doi']}" if x.get("doi") else x.get("url", "")
        url = link.replace("<", "%3C").replace(">", "%3E").replace("%", r"\%").replace("#", r"\#")
        tail = f"doi:{x['doi']}" if x.get("doi") else re.sub(r"^https?://", "", link)
        title = esc(x["t"]) + ("" if x["t"].endswith(("?", ".")) else ".")
        shown = r"\allowbreak ".join(esc(piece) for piece in re.split(r"(?<=[/.\-])", tail))
        out.append(rf"\bibitem{{{key}}}{'*' if key in partial else ''} {esc(who)}. {title} \emph{{{esc(x['j'])}}}.{place}" + (f" {x['nota']}" if x.get("nota") else "")
                   + (rf" \href{{{url}}}{{{shown}}}" if link else ""))
    return "\n".join(out)


def partial_keys() -> set[str]:
    """Los que Pulsar marca «Solo el resumen» y los que solo cita un paper y se leyeron así."""
    from .. import dashboard, futuro
    known = json.loads((HERE / "referencias.json").read_text(encoding="utf-8"))
    listed = {**dashboard.GYM_REFS, **dashboard.RUN_REFS, **futuro.REFS}
    return {k for k, (text, _) in listed.items() if text.startswith(dashboard.SUMMARY_ONLY)} | {k for k, x in known.items() if x.get("resumen")}


# ------------------------------------------------------------------ armarlo


def tex(name: str, data: dict[str, Any], day: date) -> str:
    paper = PAPERS[name]
    text = (HERE / f"{name}.tex").read_text(encoding="utf-8")
    v = paper.numbers(data)
    for key, piece in paper.pieces(data, v).items():
        text = text.replace(f"<<{key}>>", piece)
    order: list[str] = []
    for group in re.findall(r"\\cite\{([^}]+)\}", text):
        order += [k for k in group.split(",") if k not in order]
    partial = partial_keys() & set(order)
    v |= {"version": paper.version, "fecha": f"{day.day} de {MONTHS[day.month - 1]} de {day.year}", "huella": cuentas.rules(data), "revisados": str(paper.checked),
          "estudios": str(len(order)), "resumenes": str(len(partial)), "completos": str(len(order) - len(partial)), "referencias": references(order, partial)}
    text = re.sub(r"<<(\w+)>>", lambda m: v[m[1]], text)
    return text.replace("²", r"\textsuperscript{2}").replace("½", r"\textonehalf{}").replace("¿", r"\textquestiondown{}").replace("«", r"\guillemotleft{}").replace("»", r"\guillemotright{}").replace("·", r"\textperiodcentered{}")


def build(name: str, day: date | None = None, keep: Path | None = None) -> dict[str, Any]:
    paper = PAPERS[name]
    data, day = paper.data(), day or date.today()
    # sin la hora ni la zona de este computador: solo el día
    fixed = os.environ | {"SOURCE_DATE_EPOCH": str(int(datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc).timestamp())), "FORCE_SOURCE_DATE": "1"}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        folder = keep or Path(temporary)
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.tex").write_text(tex(name, data, day), encoding="utf-8", newline="\n")
        for _ in range(3):  # las citas y las figuras quedan en su lugar a la tercera
            done = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", f"{name}.tex"], cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace", env=fixed)
            if done.returncode:
                raise SystemExit("LaTeX no pudo armar el paper:\n" + done.stdout[-3000:])
        log = (folder / f"{name}.log").read_text(encoding="utf-8", errors="replace")
        for old in folder.glob("pagina-*.png"):
            old.unlink()
        subprocess.run(["pdftoppm", "-r", str(DPI), "-png", f"{name}.pdf", "pagina"], cwd=folder, check=True, capture_output=True)
        pages = sorted(folder.glob("pagina-*.png"))
        OUT.mkdir(parents=True, exist_ok=True)
        for old in OUT.glob(f"{name}*"):
            old.unlink()
        shutil.copyfile(folder / f"{name}.pdf", OUT / f"{name}.pdf")
        for n, page in enumerate(pages, 1):
            shrink(page, OUT / f"{name}-{n:02d}.png")
        info = {"paginas": len(pages), "reglas": cuentas.rules(data), "fecha": day.isoformat(), "version": paper.version,
                "huellas": {f.name: hashlib.sha256(f.read_bytes()).hexdigest()[:10] for f in sorted(OUT.glob(f"{name}*"))}}
        listed = OUT / "papel.json"
        others = json.loads(listed.read_text(encoding="utf-8")) if listed.is_file() else {}
        listed.write_text(json.dumps(dict(sorted({**others, name: info}.items())), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        return info | {"avisos": re.findall(r"(?:Overfull \\hbox.*|LaTeX Warning: (?:Citation|Reference).*)", log)}


INKS = ((25, 25, 25), (91, 96, 106), (167, 173, 184), (23, 87, 172), (132, 185, 243), (244, 114, 48))  # los colores del paper


def shrink(page: Path, out: Path) -> None:
    """La página con sus propios colores y los pasos hasta el blanco: pesa la cuarta parte y se ve igual."""
    from PIL import Image
    papers = ((255, 255, 255), (233, 241, 251), (253, 235, 225), (242, 243, 245))
    steps = [tuple(round(c + (w - c) * k / 9) for c, w in zip(ink, (255, 255, 255))) for ink in INKS for k in range(9)]
    colors = list(dict.fromkeys([*papers, *steps]))
    chart = Image.new("P", (1, 1))
    chart.putpalette([c for color in colors for c in color] + [255] * (3 * (256 - len(colors))))
    with Image.open(page) as image:
        image.convert("RGB").quantize(palette=chart, dither=Image.Dither.NONE).save(out, optimize=True)


if __name__ == "__main__":
    asked = [x for x in sys.argv[1:] if x in PAPERS] or list(PAPERS)
    where = next((Path(x) for x in sys.argv[1:] if x not in PAPERS), None)
    for each in asked:
        print(json.dumps(build(each, keep=where / each if where else None), ensure_ascii=False, indent=1))
