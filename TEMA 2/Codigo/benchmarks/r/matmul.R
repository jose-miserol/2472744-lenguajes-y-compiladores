# Multiplicacion densa de matrices N x N (nucleo explicito i-k-j)
# Lenguaje: R (GNU R Bytecode VM)
# Equivalencia algoritmica estricta: arreglos planos 1D (row-major) sin atajos BLAS (%*%)

args <- commandArgs(trailingOnly = TRUE)
N <- if (length(args) >= 1L) suppressWarnings(as.integer(args[1L])) else 200L
if (is.na(N) || N < 1L) {
  stop("Error: N debe ser un entero positivo.")
}

inicializar_matrices <- function(n) {
  total <- as.double(n) * as.double(n)
  A <- numeric(total)
  B <- numeric(total)
  indices <- seq_len(n) - 1L
  for (i in indices) {
    fila_offset <- i * n
    for (j in indices) {
      idx <- fila_offset + j + 1L
      A[idx] <- ((i * 31L + j * 17L) %% 97L) / 97.0
      B[idx] <- ((i * 13L + j * 29L) %% 89L) / 89.0
    }
  }
  list(A = A, B = B)
}

multiplicar_matrices <- function(A, B, n) {
  C <- numeric(as.double(n) * as.double(n))
  indices <- seq_len(n) - 1L
  for (i in indices) {
    i_offset <- i * n
    for (k in indices) {
      a_ik <- A[i_offset + k + 1L]
      if (a_ik != 0.0) {
        k_offset <- k * n
        for (j in indices) {
          c_idx <- i_offset + j + 1L
          C[c_idx] <- C[c_idx] + a_ik * B[k_offset + j + 1L]
        }
      }
    }
  }
  C
}

# Precompilacion a bytecode antes del cronometro para aislar el kernel del overhead JIT
multiplicar_matrices <- compiler::cmpfun(multiplicar_matrices)

mats <- inicializar_matrices(N)

t_inicio <- proc.time()[["elapsed"]]
C <- multiplicar_matrices(mats$A, mats$B, N)
t_fin <- proc.time()[["elapsed"]]

tiempo_ms <- (t_fin - t_inicio) * 1000.0
# Acumulacion secuencial explicita en doble precision (sum() de R acumula en long double)
checksum <- 0.0
for (v in C) checksum <- checksum + v

cat(sprintf("LANG=R N=%d TIME_MS=%.4f CHECKSUM=%.6f\n", N, tiempo_ms, checksum))
