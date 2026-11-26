#!/usr/bin/env python3
"""
indigenous_to_elf64.py
Orquestador neuro-simbolico: lengua indigena (pemon / warao) -> NASM x86_64 -> ELF64.

Fases:
  1. Anclaje linguistico (normalizacion + glosario morfologico)  -> ground_indigenous_prompt
  2. Sintesis restringida (LLM + GBNF; por defecto un adaptador determinista)
  3. Verificacion: conformidad con la gramatica + auditoria de syscalls + nasm + ld
     (con bucle de autorreparacion sobre stderr)
  4. Auditoria binaria: readelf, objdump y ejecucion en proceso con limites

Grupo Binarios en Fuga - Lenguajes y Compiladores, UNEG, 2026-II.
"""
from __future__ import annotations

import argparse
import json
import re
try:
    import resource
except ImportError:  # Windows / entornos no POSIX
    resource = None  # type: ignore[assignment]
import shutil
import subprocess
import sys
import tempfile
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

HERE = Path(__file__).resolve().parent
LEXICON: Dict = json.loads((HERE / "lexicon.json").read_text(encoding="utf-8"))
NASM_GBNF_GRAMMAR: str = (HERE / "nasm_subset.gbnf").read_text(encoding="utf-8")

LLMBackend = Callable[[str, Dict], str]


@dataclass
class CompilationResult:
    success: bool
    asm_source: str
    binary_path: Optional[Path]
    stdout_run: str
    disassembly: str
    elf_header: str
    attempts: int
    diagnostics: List[str]


# ---------------------------------------------------------------------------
# Fase 1: anclaje linguistico
# ---------------------------------------------------------------------------
def normalize_indigenous_text(text: str) -> str:
    """Minusculas, sin dieresis/tildes ni ':' de alargamiento; conserva el apostrofo glotal."""
    text = text.lower().replace(":", "")
    for ch in ("’", "‘", "ʼ", "`"):
        text = text.replace(ch, "'")
    decomposed = unicodedata.normalize("NFD", text)
    stripped = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", stripped).strip()


def ground_indigenous_prompt(prompt: str, lang: str) -> Dict:
    """Extrae numerales y primitivas en orden de aparicion, sin solapar compuestos."""
    if lang not in ("pemon", "warao"):
        raise ValueError(f"Lengua no soportada: {lang}. Use 'pemon' o 'warao'.")
    lex = LEXICON[lang]
    norm = normalize_indigenous_text(prompt)

    occupied: List[Tuple[int, int]] = []
    num_hits: List[Tuple[int, str, int]] = []
    for phrase, val in sorted(lex["numerals"].items(), key=lambda kv: -len(kv[0])):
        for m in re.finditer(rf"(?<![a-z']){re.escape(phrase)}(?![a-z'])", norm):
            s, e = m.span()
            if all(e <= os_ or s >= oe for os_, oe in occupied):
                occupied.append((s, e))
                num_hits.append((s, phrase, val))
    num_hits.sort()

    prim_hits: List[Tuple[int, str, str]] = []
    for lemma, info in lex["primitives"].items():
        for m in re.finditer(rf"(?<![a-z']){re.escape(lemma)}(?![a-z'])", norm):
            prim_hits.append((m.start(), lemma, info["op"]))
    prim_hits.sort()

    return {
        "language": lang,
        "typology": lex["order"],
        "original_prompt": prompt,
        "normalized_prompt": norm,
        "extracted_numerals": [(p, v) for _, p, v in num_hits],
        "extracted_primitives": [(l, op) for _, l, op in prim_hits],
    }


# ---------------------------------------------------------------------------
# Fase 2 (adaptador): prompt y backend por defecto
# ---------------------------------------------------------------------------
def build_grounded_llm_prompt(grounding: Dict, previous_error: Optional[str] = None) -> str:
    repair = ""
    if previous_error:
        repair = (
            "\n[REPARACION REQUERIDA]\nEl intento anterior fallo con:\n"
            f"{previous_error}\nCorrige solo las lineas defectuosas.\n"
        )
    return (
        "Eres un compilador semantico hacia NASM x86_64 Linux (System V ABI, sin libc).\n"
        f"Idioma origen: {grounding['language']} ({grounding['typology']})\n"
        f"Entrada original: {grounding['original_prompt']}\n"
        f"Numerales detectados: {grounding['extracted_numerals']}\n"
        f"Primitivas detectadas: {grounding['extracted_primitives']}\n"
        "Reglas: solo section .data (opcional) y section .text con global _start; "
        "datos con [rel etiqueta]; solo sys_write (rax=1) y sys_exit (rax=60).\n"
        f"{repair}Emite unicamente NASM valido segun la gramatica."
    )


def default_constrained_llm_stub(llm_prompt: str, grounding: Dict) -> str:
    """Adaptador DETERMINISTA de referencia (no es un LLM).

    Sustituible por LlamaCppBackend (llm_backends.py) con la gramatica GBNF.
    Demuestra la tarea de la prueba de concepto: sumar dos numerales y mostrar el resultado.
    """
    nums = [v for _, v in grounding["extracted_numerals"]]
    if len(nums) < 2:
        raise ValueError("La demo requiere al menos dos numerales en la frase.")
    a, b = nums[0], nums[1]
    if a + b > 9:
        raise ValueError("La demo imprime un solo digito: la suma debe ser <= 9.")
    tag = "Pemon" if grounding["language"] == "pemon" else "Warao"
    header = f"{tag}: {a} + {b} = "
    return (
        "section .data\n"
        f'    msg db "{header}"\n'
        "    digit db 0x30, 10\n"
        "section .text\n"
        "global _start\n"
        "_start:\n"
        f"    mov rax, {a}\n"
        f"    mov rbx, {b}\n"
        "    add rax, rbx\n"
        "    add al, 0x30\n"
        "    mov [rel digit], al\n"
        "    mov rax, 1\n"
        "    mov rdi, 1\n"
        "    lea rsi, [rel msg]\n"
        f"    mov rdx, {len(header) + 2}\n"
        "    syscall\n"
        "    mov rax, 60\n"
        "    xor rdi, rdi\n"
        "    syscall\n"
    )


# ---------------------------------------------------------------------------
# Fase 3a: conformidad con la gramatica (espejo en Python de nasm_subset.gbnf)
# ---------------------------------------------------------------------------
_REG = r"(?:rax|rbx|rcx|rdx|rsi|rdi|al|bl|cl|dl)"
_NUM = r"(?:0x[0-9a-fA-F]+|[0-9]+)"
_ID = r"[a-z_][a-z0-9_]*"
_MEM = rf"\[rel {_ID}\]"
_OPD = rf"(?:{_REG}|{_NUM}|{_MEM})"
_DBITEM = rf'(?:"[^"\n\r]+"|{_NUM})'
_INSTR_RE = re.compile(
    "^    (?:"
    + "|".join(
        [
            rf"mov {_REG}, {_OPD}",
            rf"mov {_MEM}, {_REG}",
            rf"lea {_REG}, {_MEM}",
            rf"add {_REG}, {_OPD}",
            rf"sub {_REG}, {_OPD}",
            rf"xor {_REG}, {_REG}",
            rf"cmp {_REG}, {_OPD}",
            rf"(?:jmp|jz|jnz|jg|jl) {_ID}",
            "syscall",
        ]
    )
    + ")$"
)
_DATA_RE = re.compile(rf"^    {_ID} db {_DBITEM}(?:, {_DBITEM})*$")
_LABEL_RE = re.compile(rf"^{_ID}:$")


def grammar_conformance(asm: str) -> Tuple[bool, str]:
    """Comprueba que el texto pertenece a L(G_NASM) definido en nasm_subset.gbnf."""
    if not asm.endswith("\n"):
        return False, "El programa debe terminar en salto de linea."
    lines = asm.split("\n")[:-1]
    i = 0
    if lines and lines[0] == "section .data":
        i = 1
        n_data = 0
        while i < len(lines) and lines[i] != "section .text":
            if not _DATA_RE.match(lines[i]):
                return False, f"Linea {i + 1} fuera de la gramatica (.data): {lines[i]!r}"
            n_data += 1
            i += 1
        if n_data == 0:
            return False, "section .data sin datos."
    if lines[i : i + 3] != ["section .text", "global _start", "_start:"]:
        return False, "Falta cabecera 'section .text / global _start / _start:'."
    i += 3
    body = lines[i:]
    if not body:
        return False, "Cuerpo de .text vacio."
    for k, ln in enumerate(body, start=i + 1):
        if not (_LABEL_RE.match(ln) or _INSTR_RE.match(ln)):
            return False, f"Linea {k} fuera de la gramatica: {ln!r}"
    return True, "Conforme con la gramatica."


# ---------------------------------------------------------------------------
# Fase 3b: auditoria estatica de syscalls
# ---------------------------------------------------------------------------
ALLOWED_MNEMONICS = {"mov", "lea", "add", "sub", "xor", "cmp", "jmp", "jz", "jnz", "jg", "jl", "syscall"}
_RAX_ALIASES = {"rax", "eax", "ax", "al", "ah"}


def _parse_int_literal(token: str) -> int:
    """Convierte entero decimal (incluso con ceros a la izquierda) o hexadecimal 0x..."""
    return int(token, 16) if token.lower().startswith("0x") else int(token, 10)


def static_safety_audit(asm_code: str) -> Tuple[bool, str]:
    """Lista blanca: solo sys_write (1) y sys_exit (60) con rax constante conocida.

    Conservadora: cualquier escritura a rax/eax/ax/al/ah distinta de `mov rax, <imm>`,
    cualquier etiqueta y cualquier syscall invalidan el valor conocido de rax.
    Limite: no analiza el contenido de rsi/rdx (un write podria filtrar memoria propia).
    """
    lines = [ln.strip() for ln in asm_code.splitlines() if ln.strip() and not ln.strip().startswith(";")]
    if "global _start" not in lines or "_start:" not in lines:
        return False, "Falta 'global _start' o '_start:'."

    rax: Optional[int] = None
    in_text = False
    for ln in lines:
        if ln.startswith("section "):
            if ln not in ("section .data", "section .text"):
                return False, f"Seccion no permitida: '{ln}'"
            in_text = ln == "section .text"
            continue
        if ln == "global _start":
            continue
        if re.fullmatch(_ID + ":", ln):
            rax = None
            continue
        if not in_text:
            if not re.fullmatch(_ID + r"\s+db\s+.+", ln):
                return False, f"Directiva no permitida en .data: {ln}"
            continue

        parts = ln.split(None, 1)
        mn = parts[0]
        if mn not in ALLOWED_MNEMONICS:
            return False, f"Instruccion prohibida: '{mn}'"
        if mn == "syscall":
            if rax not in (1, 60):
                return False, f"Syscall bloqueada (rax={rax}). Solo sys_write(1) y sys_exit(60)."
            rax = None  # el kernel devuelve el resultado en rax
            continue
        ops = [o.strip() for o in parts[1].split(",")] if len(parts) == 2 else []
        if ops and ops[0].lower() in _RAX_ALIASES:
            if mn == "mov" and ops[0] == "rax" and len(ops) == 2 and re.fullmatch(_NUM, ops[1]):
                rax = _parse_int_literal(ops[1])
            else:
                rax = None
    return True, "Auditoria estatica aprobada."


# ---------------------------------------------------------------------------
# Fases 3-4: compilar, reparar, auditar
# ---------------------------------------------------------------------------
def _limits() -> None:  # se ejecuta en el hijo antes de exec (solo POSIX)
    if resource is not None:
        resource.setrlimit(resource.RLIMIT_CPU, (2, 2))
        resource.setrlimit(resource.RLIMIT_FSIZE, (1 << 20, 1 << 20))


def compile_and_audit(
    indigenous_prompt: str,
    lang: str = "pemon",
    llm_backend: Optional[LLMBackend] = None,
    max_retries: int = 3,
    work_dir: Optional[Path] = None,
    run_binary: bool = True,
) -> CompilationResult:
    for tool in ("nasm", "ld"):
        if shutil.which(tool) is None:
            raise EnvironmentError(f"'{tool}' no esta en PATH. Instale nasm y binutils.")

    grounding = ground_indigenous_prompt(indigenous_prompt, lang)
    backend = llm_backend or default_constrained_llm_stub
    out = Path(work_dir) if work_dir else Path(tempfile.mkdtemp(prefix="indig_elf64_"))
    out.mkdir(parents=True, exist_ok=True)

    diag: List[str] = []
    last_error: Optional[str] = None
    asm = ""
    for attempt in range(1, max_retries + 1):
        asm = backend(build_grounded_llm_prompt(grounding, last_error), grounding)

        ok, msg = grammar_conformance(asm)
        diag.append(f"[{attempt}] gramatica: {msg}")
        if not ok:
            last_error = msg
            continue
        ok, msg = static_safety_audit(asm)
        diag.append(f"[{attempt}] auditoria: {msg}")
        if not ok:
            last_error = msg
            continue

        asm_p, obj_p, bin_p = out / "program.asm", out / "program.o", out / "program"
        asm_p.write_text(asm, encoding="utf-8")
        r = subprocess.run(["nasm", "-f", "elf64", str(asm_p), "-o", str(obj_p)], capture_output=True, text=True)
        if r.returncode != 0:
            last_error = f"nasm:\n{r.stderr.strip()}"
            diag.append(f"[{attempt}] {last_error}")
            continue
        r = subprocess.run(["ld", str(obj_p), "-o", str(bin_p)], capture_output=True, text=True)
        if r.returncode != 0 or r.stderr.strip():
            last_error = f"ld:\n{r.stderr.strip()}"
            diag.append(f"[{attempt}] {last_error}")
            continue

        hdr = subprocess.run(["readelf", "-h", str(bin_p)], capture_output=True, text=True).stdout if shutil.which("readelf") else ""
        dis = subprocess.run(["objdump", "-d", "-M", "intel", str(bin_p)], capture_output=True, text=True).stdout if shutil.which("objdump") else ""

        stdout, ok_run = "", True
        if run_binary:
            try:
                run_kwargs = {"capture_output": True, "text": True, "timeout": 5}
                if resource is not None:
                    run_kwargs["preexec_fn"] = _limits
                e = subprocess.run([str(bin_p)], **run_kwargs)
                stdout, ok_run = e.stdout, e.returncode == 0
                diag.append(f"[{attempt}] ejecucion: exit={e.returncode}")
            except subprocess.TimeoutExpired:
                ok_run = False
                diag.append(f"[{attempt}] ejecucion: timeout")
        return CompilationResult(ok_run, asm, bin_p, stdout, dis, hdr, attempt, diag)

    return CompilationResult(False, asm, None, "", "", "", max_retries, diag)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Lengua indigena -> NASM -> ELF64")
    ap.add_argument("--lang", choices=["pemon", "warao"], required=True)
    ap.add_argument("--text", required=True, help="Instruccion en lengua indigena")
    ap.add_argument("--out", default="build", help="Directorio de salida")
    ap.add_argument("--ground-only", action="store_true", help="Solo fase 1 (anclaje)")
    ap.add_argument("--llm-url", help="URL de llama-server (usa nasm_subset.gbnf, T=0)")
    args = ap.parse_args(argv)

    if args.ground_only:
        print(json.dumps(ground_indigenous_prompt(args.text, args.lang), indent=2, ensure_ascii=False))
        return 0

    backend: Optional[LLMBackend] = None
    if args.llm_url:
        from llm_backends import LlamaCppBackend

        backend = LlamaCppBackend(args.llm_url, NASM_GBNF_GRAMMAR)

    res = compile_and_audit(args.text, args.lang, backend, work_dir=Path(args.out))
    print("\n".join(res.diagnostics))
    if res.success:
        print(f"\nBinario: {res.binary_path}\nSalida: {res.stdout_run.strip()}")
        return 0
    print("\nNo se pudo generar el binario.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
