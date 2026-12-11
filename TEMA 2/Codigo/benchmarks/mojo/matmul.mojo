# Multiplicacion densa de matrices N x N (nucleo explicito i-k-j)
# Lenguaje: Mojo 1.x (Compilacion nativa MLIR + LLVM, ownership sin GC)
# Equivalencia algoritmica estricta: arreglos planos 1D (row-major) sin atajos BLAS
# Nota: a y b usan la convencion por defecto (referencia inmutable) para compilar sin
# advertencias en Mojo 1.0, 1.1, 1.2 y nightly.
# Uso: mojo build benchmarks/mojo/matmul.mojo -o benchmarks/mojo/matmul && ./benchmarks/mojo/matmul 200

from std.collections import List
from std.sys import argv
from std.time import perf_counter_ns


def inicializar_matrices(
    n: Int, mut a: List[Float64], mut b: List[Float64]
):
    for i in range(n):
        for j in range(n):
            a.append(Float64((i * 31 + j * 17) % 97) / 97.0)
            b.append(Float64((i * 13 + j * 29) % 89) / 89.0)


def multiplicar_matrices(
    a: List[Float64], b: List[Float64], n: Int
) -> List[Float64]:
    var total = n * n
    var c = List[Float64](length=total, fill=0.0)

    for i in range(n):
        var i_offset = i * n
        for k in range(n):
            var a_ik = a[i_offset + k]
            if a_ik != 0.0:
                var k_offset = k * n
                for j in range(n):
                    c[i_offset + j] += a_ik * b[k_offset + j]
    return c^


def main() raises:
    var n: Int = 200
    var args = argv()
    if len(args) >= 2:
        n = atol(args[1])
    if n <= 0:
        raise Error("N debe ser un entero positivo.")

    var total = n * n
    var a = List[Float64](capacity=total)
    var b = List[Float64](capacity=total)
    inicializar_matrices(n, a, b)

    var t_inicio = perf_counter_ns()
    var c = multiplicar_matrices(a, b, n)
    var t_fin = perf_counter_ns()

    var tiempo_ms = Float64(t_fin - t_inicio) / 1_000_000.0
    var checksum: Float64 = 0.0
    for idx in range(total):
        checksum += c[idx]

    print(
        "LANG=Mojo N=",
        n,
        " TIME_MS=",
        tiempo_ms,
        " CHECKSUM=",
        checksum,
        sep="",
    )
