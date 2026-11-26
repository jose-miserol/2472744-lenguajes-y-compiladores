#!/usr/bin/env python3
"""
puturu_cli.py  -  Puturu-ASM (pemon) / Warao-Bin (warao)
RETO EVALUADO: retroalimentacion pedagogica intercultural para errores de nasm/ld.

Intercepta stderr de nasm/ld, clasifica el error con reglas deterministas (patrones
verificados contra nasm 2.16 y GNU ld) y devuelve: explicacion glosada en lengua
originaria + nota en espanol + pista. Solo si ninguna regla aplica y se entrega un
`llm_refiner`, se consulta un LLM con temperatura 0.0 (Leinonen et al., 2023).

AVISO HONESTO: las frases en pemon/warao son marcos glosados construidos con lexico de
las fuentes citadas; NO estan validadas por hablantes nativos y no deben presentarse
como textos gramaticalmente revisados. Ver 'LIMITES' en el informe.

Uso:
  python3 puturu_cli.py --lang pemon --asm programa.asm
  python3 puturu_cli.py --lang warao --stderr "a.asm:4: error: ..."
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, Optional

DISCLAIMER = "[Aviso] Lexico glosado (Armellada; Barral; Romero-Figueroa), pendiente de validacion por hablantes."


@dataclass
class PedagogicalFeedback:
    language: str
    raw_stderr: str
    error_category: str
    line_number: Optional[int]
    indigenous_explanation: str
    spanish_bilingual_note: str
    actionable_hint: str


ERROR_TAXONOMY: Dict[str, Dict] = {
    "INVALID_OPERANDS": {
        "pattern": re.compile(r"(?P<file>[^:\s]+):(?P<line>\d+):\s*error:\s*invalid combination of opcode and operands", re.I),
        "pemon_msg": "Manen dau (linea {line}): registros chikaicharo pra ichi. Konekako saköne registros de igual tamano.",
        "warao_msg": "Tamaha linea {line} yakera omi: manamo registros tamano jisaka takitane.",
        "es_note": "Combinacion de operandos invalida en la linea {line}: ambos operandos deben tener el mismo ancho (p. ej. rax con rbx) y no se permite memoria a memoria.",
        "hint": "Revisa si mezclas un registro de 8 bits (al) con uno de 64 bits (rax), o dos accesos a memoria.",
    },
    "UNDEFINED_SYMBOL": {
        "pattern": re.compile(r"(?P<file>[^:\s]+):(?P<line>\d+):\s*error:\s*symbol [`'](?P<sym>[^'`]+)'\s+(?:not defined|undefined)", re.I),
        "pemon_msg": "Manen dau (linea {line}): '{sym}' pra ichi. Remato section .data o etiqueta dau.",
        "warao_msg": "Tamaha linea {line}: '{sym}' omi. Section .data o etiqueta teribukitane.",
        "es_note": "El simbolo '{sym}' no esta declarado (linea {line}).",
        "hint": "Declara '{sym}:' en .text o '{sym} db ...' en .data antes de usar [rel {sym}].",
    },
    "MISSING_ENTRY_START": {
        "pattern": re.compile(r"cannot find entry symbol _start", re.I),
        "pemon_msg": "Manen enlazado dau: '_start' pra ichi. Konekako 'global _start' y '_start:' section .text dau.",
        "warao_msg": "Enlazador ld: '_start' omi. Section .text 'global _start' y '_start:' takitane.",
        "es_note": "ld no encuentra '_start'. Es solo una advertencia: usa una direccion por defecto y el programa puede fallar.",
        "hint": "Agrega 'global _start' y '_start:' al inicio de .text.",
    },
    "PARSE_ERROR": {
        "pattern": re.compile(r"(?P<file>[^:\s]+):(?P<line>\d+):\s*error:\s*(?:parser:|comma, colon|label or instruction|expression syntax|unterminated|expected)", re.I),
        "pemon_msg": "Manen escritura dau (linea {line}): sintaxis pra ichi. Remato comas, corchetes y mnemonico.",
        "warao_msg": "Tamaha linea {line}: sintaxis omi. Comas, corchetes y mnemonico teribukitane.",
        "es_note": "Error de sintaxis en la linea {line}: la linea incumple la gramatica de NASM.",
        "hint": "Revisa comas entre operandos, comillas sin cerrar o simbolos no validos.",
    },
}


def build_pedagogical_llm_prompt(stderr_text: str, source: str, lang: str) -> str:
    vocab = (
        "Usa lexico pemon verificado: manen (problema), pra ichi (no hay), remato (revisar), konekako (haz), dau (en)."
        if lang == "pemon"
        else "Usa lexico warao verificado: takitane (hacer), teribukitane (leer), warakitane (hablar), yakera (bueno), omi (falta)."
    )
    return (
        f"Eres un tutor intercultural de Lenguajes y Compiladores ({lang}).\n"
        "NO escribas la solucion completa; explica la causa y como corregirla.\n"
        f"{vocab}\nCodigo del estudiante:\n{source}\nDiagnostico del compilador:\n{stderr_text}\n"
        "Responde en 3 bloques: (1) lengua originaria, (2) espanol, (3) pista."
    )


def translate_compiler_error(
    stderr_text: str,
    source_code: str,
    lang: str = "pemon",
    llm_refiner: Optional[Callable[[str, float], str]] = None,
) -> PedagogicalFeedback:
    if lang not in ("pemon", "warao"):
        raise ValueError("lang debe ser 'pemon' o 'warao'.")
    for cat, spec in ERROR_TAXONOMY.items():
        m = spec["pattern"].search(stderr_text)
        if m:
            gd = m.groupdict()
            line = int(gd["line"]) if gd.get("line") else None
            fmt = {"line": line if line is not None else "?", "sym": gd.get("sym") or ""}
            return PedagogicalFeedback(
                lang, stderr_text.strip(), cat, line,
                spec[f"{lang}_msg"].format(**fmt), spec["es_note"].format(**fmt), spec["hint"].format(**fmt),
            )
    if llm_refiner is not None:
        txt = llm_refiner(build_pedagogical_llm_prompt(stderr_text, source_code, lang), 0.0)
        return PedagogicalFeedback(lang, stderr_text.strip(), "LLM_ASSISTED", None, txt,
                                   "Diagnostico asistido por modelo (T=0.0).", "Revisa la linea indicada.")
    return PedagogicalFeedback(
        lang, stderr_text.strip(), "UNCLASSIFIED", None,
        "Manen dau: remato codigo fuente." if lang == "pemon" else "Tamaha codigo fuente teribukitane.",
        f"Error no catalogado: {stderr_text.strip()}", "Lee el mensaje original de la herramienta.",
    )


def format_cli_report(fb: PedagogicalFeedback) -> str:
    title = "PUTURU-ASM (pemon)" if fb.language == "pemon" else "WARAO-BIN (warao)"
    return (
        f"=== {title} | [{fb.error_category}] ===\n"
        f"[Lengua originaria]: {fb.indigenous_explanation}\n"
        f"[Espanol tecnico]  : {fb.spanish_bilingual_note}\n"
        f"[Pista]            : {fb.actionable_hint}\n"
        f"[Mensaje original] : {fb.raw_stderr}\n{DISCLAIMER}"
    )


def check_assembly(asm_path: Path) -> str:
    """Ejecuta nasm y ld sobre el archivo y devuelve el stderr combinado ('' si no hay problemas)."""
    if not (shutil.which("nasm") and shutil.which("ld")):
        raise EnvironmentError("Se requieren nasm y ld en PATH.")
    with tempfile.TemporaryDirectory() as td:
        obj, exe = Path(td, "o.o"), Path(td, "exe")
        r = subprocess.run(["nasm", "-f", "elf64", str(asm_path), "-o", str(obj)], capture_output=True, text=True)
        if r.returncode != 0:
            return r.stderr
        r = subprocess.run(["ld", str(obj), "-o", str(exe)], capture_output=True, text=True)
        return r.stderr


def main(argv: Optional[list] = None) -> int:
    ap = argparse.ArgumentParser(description="Retroalimentacion intercultural para nasm/ld")
    ap.add_argument("--lang", choices=["pemon", "warao"], default="pemon")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--asm", type=Path, help="Archivo .asm a verificar con nasm+ld")
    g.add_argument("--stderr", help="Texto de error ya capturado")
    a = ap.parse_args(argv)

    if a.asm:
        if not a.asm.is_file():
            print(f"Archivo no encontrado: {a.asm}", file=sys.stderr)
            return 2
        src = a.asm.read_text(encoding="utf-8")
        err = check_assembly(a.asm)
    else:
        err, src = a.stderr, ""
    if not err.strip():
        print("Sin errores ni advertencias (nasm y ld).")
        return 0
    print(format_cli_report(translate_compiler_error(err, src, a.lang)))
    return 1


if __name__ == "__main__":
    sys.exit(main())
