#!/usr/bin/env python3
"""
bpe_fertility.py
Simulacion de juguete de la fertilidad de tokenizacion (tokens por palabra).

Entrena un BPE a nivel de BYTES (como GPT-2) con N fusiones sobre un corpus pequeno
sesgado hacia ingles y espanol tecnicos, y mide F = tokens / palabras sobre frases
equivalentes en cuatro lenguas. NO mide tokenizadores comerciales: ilustra el mecanismo.
Los resultados dependen del corpus de entrenamiento (definido abajo) y son reproducibles.

Uso: python3 bpe_fertility.py [--merges 80] [--md salida.md]
"""
from __future__ import annotations

import argparse
from collections import Counter
from typing import Dict, List, Tuple

TRAIN_EN = """
add two and three then write the result and exit the program
the compiler reads the source code and writes the binary file
write a function that adds two numbers and returns the result
the register holds the value and the program writes the output
read the input then print the result and exit with zero
the linker reads the object file and writes the executable
load the value into the register then add the number and store the result
the assembler translates the source into machine code and the loader runs it
""".strip().splitlines()

TRAIN_ES = """
sumar dos y tres escribir el resultado y salir del programa
el compilador lee el codigo fuente y escribe el archivo binario
escribir una funcion que suma dos numeros y devuelve el resultado
el registro guarda el valor y el programa escribe la salida
leer la entrada luego imprimir el resultado y salir con cero
el enlazador lee el archivo objeto y escribe el ejecutable
cargar el valor en el registro luego sumar el numero y guardar el resultado
el ensamblador traduce el fuente a codigo maquina y el cargador lo ejecuta
""".strip().splitlines()

EVAL: Dict[str, str] = {
    "Ingles": "add two and three then write result and exit",
    "Espanol": "sumar dos y tres escribir resultado y salir",
    "Warao": "manamo dijanamo takitane yakera dibu warakitane",
    "Pemon": "saköne da'rö seurawöne konekakö wakü mayinton yiwarana",
}

Word = Tuple[bytes, ...]


def _words(lines: List[str]) -> Counter:
    c: Counter = Counter()
    for ln in lines:
        for w in ln.split():
            c[tuple(bytes([b]) for b in w.encode("utf-8"))] += 1
    return c


def train_bpe(lines: List[str], n_merges: int) -> List[Tuple[bytes, bytes]]:
    vocab = _words(lines)
    merges: List[Tuple[bytes, bytes]] = []
    for _ in range(n_merges):
        pairs: Counter = Counter()
        for w, f in vocab.items():
            for p in zip(w, w[1:]):
                pairs[p] += f
        if not pairs:
            break
        best = max(pairs, key=lambda p: (pairs[p], p))  # desempate determinista
        merges.append(best)
        new_vocab: Counter = Counter()
        for w, f in vocab.items():
            out, i = [], 0
            while i < len(w):
                if i < len(w) - 1 and (w[i], w[i + 1]) == best:
                    out.append(w[i] + w[i + 1])
                    i += 2
                else:
                    out.append(w[i])
                    i += 1
            new_vocab[tuple(out)] += f
        vocab = new_vocab
    return merges


def encode_word(word: str, merges: List[Tuple[bytes, bytes]]) -> List[bytes]:
    toks = [bytes([b]) for b in word.encode("utf-8")]
    for a, b in merges:
        i, out = 0, []
        while i < len(toks):
            if i < len(toks) - 1 and toks[i] == a and toks[i + 1] == b:
                out.append(a + b)
                i += 2
            else:
                out.append(toks[i])
                i += 1
        toks = out
    return toks


def measure(merges: List[Tuple[bytes, bytes]]) -> List[Dict]:
    rows = []
    for lang, sent in EVAL.items():
        words = sent.split()
        n_tok = sum(len(encode_word(w, merges)) for w in words)
        chars = sum(len(w) for w in words)
        rows.append({"lengua": lang, "muestra": sent, "palabras": len(words), "tokens": n_tok,
                     "fertilidad": n_tok / len(words), "cpt": chars / n_tok})
    base = rows[0]["fertilidad"]
    for r in rows:
        r["inflacion"] = r["fertilidad"] / base
    return rows


def to_markdown(rows: List[Dict], merges: int) -> str:
    out = [f"| Lengua | Muestra | Palabras | Tokens | Fertilidad | CPT | Inflacion vs. ingles |",
           "|---|---|---:|---:|---:|---:|---:|"]
    for r in rows:
        out.append(f"| {r['lengua']} | {r['muestra']} | {r['palabras']} | {r['tokens']} | "
                   f"{r['fertilidad']:.2f} | {r['cpt']:.2f} | {r['inflacion']:.2f}x |")
    out.append(f"\nBPE a nivel de bytes, {merges} fusiones, corpus de entrenamiento EN+ES de "
               f"{len(TRAIN_EN) + len(TRAIN_ES)} frases (ver bpe_fertility.py).")
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--merges", type=int, default=80)
    ap.add_argument("--md", help="Escribe la tabla en este archivo")
    a = ap.parse_args()
    merges = train_bpe(TRAIN_EN + TRAIN_ES, a.merges)
    md = to_markdown(measure(merges), a.merges)
    print(md)
    if a.md:
        with open(a.md, "w", encoding="utf-8") as f:
            f.write(md + "\n")


if __name__ == "__main__":
    main()
