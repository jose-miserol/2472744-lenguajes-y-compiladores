#!/usr/bin/env python3
"""Multiplicacion densa de matrices N x N (nucleo explicito i-k-j).
Lenguaje: Python (CPython VM).
Equivalencia algoritmica estricta: listas planas 1D (row-major) sin atajos NumPy/BLAS.
"""

import argparse
from collections.abc import Sequence
import time


def entero_positivo(valor: str) -> int:
    try:
        n = int(valor)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"N invalido: {valor!r}") from exc
    if n <= 0:
        raise argparse.ArgumentTypeError("N debe ser un entero positivo.")
    return n


def inicializar_matrices(n: int) -> tuple[list[float], list[float]]:
    if n <= 0:
        raise ValueError("n debe ser positivo")
    total = n * n
    A = [0.0] * total
    B = [0.0] * total
    for i in range(n):
        fila_offset = i * n
        for j in range(n):
            idx = fila_offset + j
            A[idx] = ((i * 31 + j * 17) % 97) / 97.0
            B[idx] = ((i * 13 + j * 29) % 89) / 89.0
    return A, B


def multiplicar_matrices(
    A: Sequence[float], B: Sequence[float], n: int
) -> list[float]:
    C = [0.0] * (n * n)
    for i in range(n):
        i_offset = i * n
        for k in range(n):
            a_ik = A[i_offset + k]
            if a_ik != 0.0:
                k_offset = k * n
                for idx, b_kj in enumerate(
                    B[k_offset : k_offset + n], i_offset
                ):
                    C[idx] += a_ik * b_kj
    return C


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Benchmark de multiplicacion densa de matrices N x N (i-k-j)."
    )
    parser.add_argument(
        "n",
        nargs="?",
        type=entero_positivo,
        default=200,
        help="Dimension cuadrada N de las matrices (por defecto: 200).",
    )
    args = parser.parse_args()
    n = args.n

    A, B = inicializar_matrices(n)

    t_inicio = time.perf_counter_ns()
    C = multiplicar_matrices(A, B, n)
    t_fin = time.perf_counter_ns()

    tiempo_ms = (t_fin - t_inicio) / 1_000_000.0
    # Acumulacion secuencial explicita para paridad estricta IEEE-754 entre CPython 3.11 y 3.12+
    checksum = 0.0
    for valor in C:
        checksum += valor
    print(f"LANG=Python N={n} TIME_MS={tiempo_ms:.4f} CHECKSUM={checksum:.6f}")


if __name__ == "__main__":
    main()
