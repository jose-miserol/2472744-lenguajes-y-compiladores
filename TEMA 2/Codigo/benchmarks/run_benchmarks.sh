#!/usr/bin/env bash
# Script automatizado de benchmarking: R, Python, Rust y Mojo
# Soporta multiples tamanos N, deteccion portable de RSS (Linux GNU time / macOS BSD time),
# medicion de RSS baseline por runtime, estadisticas robustas (Mediana / IQR) y exportacion CSV.
# Compatible con Bash 3.2+ (macOS por defecto) y Bash 4/5 (Linux).
#
# Uso:
#   ./benchmarks/run_benchmarks.sh [N_LIST] [WARMUP] [RUNS]
# Ejemplos:
#   ./benchmarks/run_benchmarks.sh 200 1 5
#   ./benchmarks/run_benchmarks.sh 200,500 1 5

set -euo pipefail
export LC_ALL=C

N_LIST_RAW="${1:-200}"
WARMUP="${2:-1}"
RUNS="${3:-5}"
BASELINE_RUNS="${BASELINE_RUNS:-5}"

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RESULTS_DIR="${ROOT_DIR}/benchmarks/results"
mkdir -p "${RESULTS_DIR}"

TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
LOG_FILE="${RESULTS_DIR}/ejecucion_${TIMESTAMP}.log"
CSV_FILE="${RESULTS_DIR}/resumen_${TIMESTAMP}.csv"

# --- Validacion estricta de parametros ---
is_uint() { [[ "$1" =~ ^[0-9]+$ ]]; }
is_pos_int() { [[ "$1" =~ ^[1-9][0-9]*$ ]]; }

if ! is_uint "${WARMUP}"; then
  echo "Error: WARMUP debe ser un entero >= 0 (recibido: '${WARMUP}')." >&2
  exit 1
fi
if ! is_pos_int "${RUNS}"; then
  echo "Error: RUNS debe ser un entero >= 1 (recibido: '${RUNS}')." >&2
  exit 1
fi
if ! is_pos_int "${BASELINE_RUNS}"; then
  echo "Error: BASELINE_RUNS debe ser un entero >= 1 (recibido: '${BASELINE_RUNS}')." >&2
  exit 1
fi

IFS=',' read -r -a N_SIZES <<< "${N_LIST_RAW// /,}"
if [[ "${#N_SIZES[@]}" -eq 0 ]]; then
  echo "Error: N_LIST no puede estar vacio." >&2
  exit 1
fi
for n_val in "${N_SIZES[@]}"; do
  if ! is_pos_int "${n_val}"; then
    echo "Error: cada valor de N debe ser un entero positivo (recibido: '${n_val}')." >&2
    exit 1
  fi
done

# --- Directorio temporal seguro ---
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR:-}"' EXIT INT TERM

# --- Deteccion portable de herramienta de medicion de RSS ---
OS_NAME="$(uname -s)"
TIME_MODE=""
TIME_BIN=""

if [[ "${OS_NAME}" == "Darwin" ]]; then
  # En macOS, /usr/bin/time -l reporta ru_maxrss en BYTES (sin depender de gtime ni su bug <1.9)
  if [[ -x /usr/bin/time ]]; then
    TIME_MODE="bsd"
    TIME_BIN="/usr/bin/time"
  fi
else
  for candidate in /usr/bin/time gtime; do
    if command -v "${candidate}" >/dev/null 2>&1 && "${candidate}" -f "%M" -o /dev/null true >/dev/null 2>&1; then
      TIME_MODE="gnu"
      TIME_BIN="${candidate}"
      break
    fi
  done
fi

if [[ -z "${TIME_MODE}" ]]; then
  echo "Error: no se encontro GNU time (-f '%M') en Linux ni /usr/bin/time -l en macOS." >&2
  exit 1
fi

# --- Afinidad de CPU opcional (taskset -c 0 en Linux) ---
TASKSET_CMD=()
if command -v taskset >/dev/null 2>&1 && taskset -c 0 true >/dev/null 2>&1; then
  TASKSET_CMD=(taskset -c 0)
fi

# Ejecuta un comando, guarda su stdout en $1 e imprime RSS pico en KiB (entero)
measure_cmd_rss_kb() {
  local out_file="$1"
  shift
  local err_file="${TMP_DIR}/cmd.err"
  local time_file="${TMP_DIR}/time.out"
  local rss_kb=""
  local rc=0

  if [[ "${TIME_MODE}" == "gnu" ]]; then
    if ! ${TASKSET_CMD[@]+"${TASKSET_CMD[@]}"} "${TIME_BIN}" -f "%M" -o "${time_file}" "$@" >"${out_file}" 2>"${err_file}"; then
      rc=$?
      echo "Error: comando fallo (exit=${rc}): $*" >&2
      [[ -s "${err_file}" ]] && cat "${err_file}" >&2
      return "${rc}"
    fi
    rss_kb="$(awk '/^[0-9]+$/ {val=$1} END {print val}' "${time_file}")"
  else
    if ! "${TIME_BIN}" -l "$@" >"${out_file}" 2>"${time_file}"; then
      rc=$?
      echo "Error: comando fallo (exit=${rc}): $*" >&2
      cat "${time_file}" >&2
      return "${rc}"
    fi
    rss_kb="$(awk '/maximum resident set size/ {printf "%.0f", $1 / 1024.0; exit}' "${time_file}")"
  fi

  if [[ -z "${rss_kb}" || ! "${rss_kb}" =~ ^[0-9]+$ ]]; then
    echo "Error: no se pudo parsear RSS pico valido desde ${TIME_BIN} (valor='${rss_kb}')." >&2
    return 1
  fi
  printf "%s\n" "${rss_kb}"
}

# Calcula estadisticas robustas de numeros en stdin (uno por linea):
# Imprime: median iqr q1 q3 min max mean sd_sample
calc_stats() {
  sort -n | awk '
    {
      a[NR] = $1 + 0.0
      sum += a[NR]
    }
    END {
      n = NR
      if (n == 0) {
        print "NaN NaN NaN NaN NaN NaN NaN NaN"
        exit 1
      }
      med  = pct(a, n, 0.50)
      q1   = pct(a, n, 0.25)
      q3   = pct(a, n, 0.75)
      iqr  = q3 - q1
      mean = sum / n
      if (n > 1) {
        ss = 0.0
        for (i = 1; i <= n; i++) {
          d = a[i] - mean
          ss += d * d
        }
        sd = sqrt(ss / (n - 1))
      } else {
        sd = 0.0
      }
      printf "%.4f %.4f %.4f %.4f %.4f %.4f %.4f %.4f\n", med, iqr, q1, q3, a[1], a[n], mean, sd
    }
    function pct(arr, n, p,    idx, lo, hi, frac) {
      if (n == 1) return arr[1]
      idx = 1 + (n - 1) * p
      lo = int(idx)
      hi = (idx > lo) ? lo + 1 : lo
      frac = idx - lo
      return arr[lo] + frac * (arr[hi] - arr[lo])
    }
  '
}

# Extrae TIME_MS y CHECKSUM de la ultima linea LANG=... con validacion numerica estricta
parse_benchmark_output() {
  local out_file="$1"
  awk '
    /^LANG=/ {
      t = ""; c = ""
      for (i = 1; i <= NF; i++) {
        if ($i ~ /^TIME_MS=/)  { t = substr($i, 9) }
        if ($i ~ /^CHECKSUM=/) { c = substr($i, 10) }
      }
      if (t != "" && c != "") {
        last_t = t
        last_c = c
      }
    }
    END {
      num_re = "^[+-]?([0-9]+(\\.[0-9]*)?|\\.[0-9]+)([eE][+-]?[0-9]+)?$"
      if (last_t ~ num_re && last_c ~ num_re) {
        printf "%.6f %.6f\n", last_t + 0.0, last_c + 0.0
      } else {
        exit 1
      }
    }
  ' "${out_file}"
}

# --- Deteccion de hardware (Linux / macOS, distinguiendo vCPU vs nucleos fisicos) ---
print_hardware_info() {
  local cpu_model="N/D"
  local cpu_topo="N/D"
  local ram_total="N/D"
  local virt_info="Bare-metal / No detectado"

  if [[ "${OS_NAME}" == "Darwin" ]]; then
    cpu_model="$(sysctl -n machdep.cpu.brand_string 2>/dev/null || echo 'N/D')"
    local phys logi mem_bytes
    phys="$(sysctl -n hw.physicalcpu 2>/dev/null || echo 'N/D')"
    logi="$(sysctl -n hw.logicalcpu 2>/dev/null || echo 'N/D')"
    mem_bytes="$(sysctl -n hw.memsize 2>/dev/null || echo '0')"
    cpu_topo="${phys} nucleos fisicos / ${logi} hilos logicos"
    if [[ "${mem_bytes}" =~ ^[1-9][0-9]*$ ]]; then
      ram_total="$(awk -v b="${mem_bytes}" 'BEGIN { printf "%.1f GiB", b / (1024*1024*1024) }')"
    fi
  else
    if command -v lscpu >/dev/null 2>&1; then
      local lscpu_out
      lscpu_out="$(lscpu 2>/dev/null || true)"
      cpu_model="$(printf "%s\n" "${lscpu_out}" | awk -F: '/^Model name:/ {gsub(/^[ \t]+/, "", $2); print $2; exit}')"
      [[ -z "${cpu_model}" ]] && cpu_model="N/D"

      local logi cores_sock sockets threads_core hv vtype
      logi="$(printf "%s\n" "${lscpu_out}" | awk -F: '/^CPU\(s\):/ {gsub(/^[ \t]+/, "", $2); print $2; exit}')"
      cores_sock="$(printf "%s\n" "${lscpu_out}" | awk -F: '/^Core\(s\) per socket:/ {gsub(/^[ \t]+/, "", $2); print $2; exit}')"
      sockets="$(printf "%s\n" "${lscpu_out}" | awk -F: '/^Socket\(s\):/ {gsub(/^[ \t]+/, "", $2); print $2; exit}')"
      threads_core="$(printf "%s\n" "${lscpu_out}" | awk -F: '/^Thread\(s\) per core:/ {gsub(/^[ \t]+/, "", $2); print $2; exit}')"
      hv="$(printf "%s\n" "${lscpu_out}" | awk -F: '/^Hypervisor vendor:/ {gsub(/^[ \t]+/, "", $2); print $2; exit}')"
      vtype="$(printf "%s\n" "${lscpu_out}" | awk -F: '/^Virtualization type:/ {gsub(/^[ \t]+/, "", $2); print $2; exit}')"

      local phys_total="N/D"
      if [[ "${cores_sock}" =~ ^[0-9]+$ && "${sockets}" =~ ^[0-9]+$ ]]; then
        phys_total="$((cores_sock * sockets))"
      fi

      if [[ -n "${hv}" ]]; then
        virt_info="${hv} (${vtype:-virtualizado})"
        cpu_topo="${logi:-N/D} vCPUs [virtualizado] (reportado: ${sockets:-?}s x ${cores_sock:-?}c x ${threads_core:-?}t)"
      else
        cpu_topo="${phys_total} nucleos fisicos / ${logi:-N/D} hilos logicos (${sockets:-?}s x ${cores_sock:-?}c x ${threads_core:-?}t)"
      fi
    elif command -v nproc >/dev/null 2>&1; then
      cpu_topo="$(nproc) hilos logicos (lscpu no disponible)"
    fi

    if [[ -r /sys/fs/cgroup/cpu.max ]]; then
      local cg_max
      cg_max="$(cat /sys/fs/cgroup/cpu.max 2>/dev/null || true)"
      if [[ "${cg_max}" != "max"* && -n "${cg_max}" ]]; then
        cpu_topo="${cpu_topo} | cgroup cpu.max=${cg_max}"
      fi
    fi

    if command -v free >/dev/null 2>&1; then
      ram_total="$(free -h 2>/dev/null | awk '/^Mem:/ {print $2; exit}')"
      [[ -z "${ram_total}" ]] && ram_total="N/D"
    fi
  fi

  echo "SO / Kernel   : $(uname -srm)"
  echo "CPU           : ${cpu_model}"
  echo "Topologia CPU : ${cpu_topo}"
  echo "Virtualizacion: ${virt_info}"
  echo "RAM Total     : ${ram_total}"
  echo "Medidor RSS   : ${TIME_BIN} (modo=${TIME_MODE})"
  if [[ "${#TASKSET_CMD[@]}" -gt 0 ]]; then
    echo "Afinidad CPU  : ${TASKSET_CMD[*]}"
  else
    echo "Afinidad CPU  : N/D (sin taskset)"
  fi
}

# --- Medicion de RSS baseline ("hello/exit") por runtime ---
measure_baseline() {
  local label="$1"
  shift
  local cmd=("$@")
  local dummy_out="${TMP_DIR}/base_${label}.out"
  local vals_mib=()

  "${cmd[@]}" >/dev/null 2>&1 || true

  for ((b=1; b<=BASELINE_RUNS; b++)); do
    local kb
    kb="$(measure_cmd_rss_kb "${dummy_out}" "${cmd[@]}")"
    vals_mib+=("$(awk -v kb="${kb}" 'BEGIN { printf "%.4f", kb / 1024.0 }')")
  done

  local stats med iqr
  stats="$(printf "%s\n" "${vals_mib[@]}" | calc_stats)"
  read -r med iqr _ <<< "${stats}"
  printf "%s\n" "${med}" > "${TMP_DIR}/baseline_${label}.mib"
  echo "  Baseline ${label} (hello/exit, n=${BASELINE_RUNS}): Mediana=${med} MiB (IQR=${iqr} MiB)"
}

# --- Ejecucion de una suite para (lenguaje, N) ---
run_suite() {
  local label="$1"
  local n_val="$2"
  shift 2
  local cmd=("$@")
  local out_file="${TMP_DIR}/run_${label}_${n_val}.out"
  local err_file="${TMP_DIR}/warmup_${label}_${n_val}.err"
  local ref_file="${TMP_DIR}/ref_checksum_${n_val}.txt"

  echo ""
  echo ">>> Ejecutando ${label} (N=${n_val})..."

  for ((w=1; w<=WARMUP; w++)); do
    if ! ${TASKSET_CMD[@]+"${TASKSET_CMD[@]}"} "${cmd[@]}" >/dev/null 2>"${err_file}"; then
      echo "  [ERROR] Warmup ${w}/${WARMUP} fallo para ${label} (N=${n_val}):" >&2
      [[ -s "${err_file}" ]] && cat "${err_file}" >&2
      return 1
    fi
  done

  local times_ms=()
  local mems_mib=()
  local last_checksum="N/D"
  local checksum_ok="OK"

  for ((r=1; r<=RUNS; r++)); do
    local rss_kb
    rss_kb="$(measure_cmd_rss_kb "${out_file}" "${cmd[@]}")"

    local parsed t_ms cksum
    if ! parsed="$(parse_benchmark_output "${out_file}")"; then
      echo "  [ERROR] Salida no parseable de ${label} en run ${r}:" >&2
      cat "${out_file}" >&2
      return 1
    fi
    read -r t_ms cksum <<< "${parsed}"

    local rss_mib
    rss_mib="$(awk -v kb="${rss_kb}" 'BEGIN { printf "%.4f", kb / 1024.0 }')"

    if [[ -f "${ref_file}" ]]; then
      local ref_val rel_ok
      ref_val="$(cat "${ref_file}")"
      rel_ok="$(awk -v a="${cksum}" -v b="${ref_val}" '
        BEGIN {
          diff = (a > b) ? (a - b) : (b - a)
          denom = (b < 0 ? -b : b)
          if (denom < 1e-12) denom = 1.0
          print (diff / denom <= 1e-5) ? "1" : "0"
        }
      ')"
      [[ "${rel_ok}" == "0" ]] && checksum_ok="MISMATCH"
    else
      printf "%s\n" "${cksum}" > "${ref_file}"
    fi

    last_checksum="${cksum}"
    echo "  Run ${r}/${RUNS}: TIME_MS=${t_ms} ms | PEAK_RSS=${rss_mib} MiB | CHECKSUM=${cksum}"
    times_ms+=("${t_ms}")
    mems_mib+=("${rss_mib}")
  done

  local t_stats t_med t_iqr t_q1 t_q3 t_min t_max t_mean t_sd
  t_stats="$(printf "%s\n" "${times_ms[@]}" | calc_stats)"
  read -r t_med t_iqr t_q1 t_q3 t_min t_max t_mean t_sd <<< "${t_stats}"

  local m_stats m_med m_iqr m_q1 m_q3 m_min m_max m_mean m_sd
  m_stats="$(printf "%s\n" "${mems_mib[@]}" | calc_stats)"
  read -r m_med m_iqr m_q1 m_q3 m_min m_max m_mean m_sd <<< "${m_stats}"

  local base_mib="0.0000"
  [[ -f "${TMP_DIR}/baseline_${label}.mib" ]] && base_mib="$(cat "${TMP_DIR}/baseline_${label}.mib")"

  local net_mib theor_mib
  net_mib="$(awk -v raw="${m_med}" -v base="${base_mib}" 'BEGIN { d = raw - base; printf "%.4f", (d > 0 ? d : 0) }')"
  theor_mib="$(awk -v n="${n_val}" 'BEGIN { printf "%.4f", (3.0 * n * n * 8.0) / (1024.0 * 1024.0) }')"

  echo "  [RESUMEN ${label} N=${n_val}] Tiempo: Mediana=${t_med} ms (IQR=${t_iqr} ms | Min=${t_min} | Max=${t_max} | Media=${t_mean}±${t_sd} ms)"
  echo "  [MEMORIA ${label} N=${n_val}] RSS Bruto=${m_med} MiB (IQR=${m_iqr}) | Baseline=${base_mib} MiB | RSS Neto Est.=${net_mib} MiB (Teorico 3*N^2*8B=${theor_mib} MiB) | Checksum=${last_checksum} [${checksum_ok}]"

  printf "%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n" \
    "${label}" "${n_val}" "${RUNS}" "${WARMUP}" \
    "${t_med}" "${t_iqr}" "${t_min}" "${t_max}" "${t_mean}" "${t_sd}" \
    "${m_med}" "${m_iqr}" "${base_mib}" "${net_mib}" "${theor_mib}" "${last_checksum}" \
    >> "${CSV_FILE}"
}

main() {
  echo "=================================================================="
  echo " BENCHMARK MULTIPLICACION DENSA DE MATRICES (N=${N_LIST_RAW})"
  echo " Warmup=${WARMUP} | Repeticiones medidas=${RUNS} | Baseline runs=${BASELINE_RUNS}"
  echo "=================================================================="
  print_hardware_info
  echo "------------------------------------------------------------------"
  echo "Versiones de Toolchains:"
  if command -v Rscript >/dev/null 2>&1; then
    echo "  R      : $(Rscript --version 2>&1 | head -n 1)"
  else
    echo "  R      : [NO INSTALADO]"
  fi
  if command -v python3 >/dev/null 2>&1; then
    echo "  Python : $(python3 --version 2>&1)"
  else
    echo "  Python : [NO INSTALADO]"
  fi
  if command -v rustc >/dev/null 2>&1; then
    echo "  Rust   : $(rustc --version 2>&1)"
  else
    echo "  Rust   : [NO INSTALADO]"
  fi
  if command -v mojo >/dev/null 2>&1; then
    echo "  Mojo   : $(mojo --version 2>&1 | head -n 1)"
  else
    echo "  Mojo   : [NO INSTALADO]"
  fi
  echo "=================================================================="

  echo "lang,n,runs,warmup,time_med_ms,time_iqr_ms,time_min_ms,time_max_ms,time_mean_ms,time_sd_ms,rss_raw_med_mib,rss_raw_iqr_mib,rss_base_med_mib,rss_net_est_mib,mem_theor_mib,checksum" > "${CSV_FILE}"

  local rust_ready=0
  local mojo_ready=0

  if command -v cargo >/dev/null 2>&1 && command -v rustc >/dev/null 2>&1; then
    echo ""
    echo ">>> Compilando Rust (cargo build --release)..."
    (cd "${ROOT_DIR}/benchmarks/rust" && cargo build --release --quiet)
    rust_ready=1
  fi

  if command -v mojo >/dev/null 2>&1; then
    echo ""
    echo ">>> Compilando Mojo (mojo build)..."
    mojo build "${ROOT_DIR}/benchmarks/mojo/matmul.mojo" -o "${ROOT_DIR}/benchmarks/mojo/matmul"
    mojo_ready=1
  fi

  echo ""
  echo ">>> Midiendo memoria RSS baseline (proceso hello/exit)..."
  if command -v Rscript >/dev/null 2>&1; then
    measure_baseline "R" Rscript -e 'cat("ok\n")'
  fi
  if command -v python3 >/dev/null 2>&1; then
    measure_baseline "Python" python3 -c 'print("ok")'
  fi
  if [[ "${rust_ready}" -eq 1 ]]; then
    printf 'fn main() { println!("ok"); }\n' > "${TMP_DIR}/hello.rs"
    rustc -C opt-level=3 -C lto=fat -C codegen-units=1 -C panic=abort \
      "${TMP_DIR}/hello.rs" -o "${TMP_DIR}/hello_rust"
    measure_baseline "Rust" "${TMP_DIR}/hello_rust"
  fi
  if [[ "${mojo_ready}" -eq 1 ]]; then
    printf 'def main():\n    print("ok")\n' > "${TMP_DIR}/hello.mojo"
    mojo build "${TMP_DIR}/hello.mojo" -o "${TMP_DIR}/hello_mojo"
    measure_baseline "Mojo" "${TMP_DIR}/hello_mojo"
  fi

  for n_val in "${N_SIZES[@]}"; do
    echo ""
    echo "=================================================================="
    echo " TAMANO DE MATRIZ: N=${n_val}x${n_val}"
    echo "=================================================================="

    if command -v Rscript >/dev/null 2>&1; then
      run_suite "R" "${n_val}" Rscript "${ROOT_DIR}/benchmarks/r/matmul.R" "${n_val}"
    else
      echo ">>> R: [PENDIENTE DE EJECUCION LOCAL]"
    fi

    if command -v python3 >/dev/null 2>&1; then
      run_suite "Python" "${n_val}" python3 "${ROOT_DIR}/benchmarks/python/matmul.py" "${n_val}"
    else
      echo ">>> Python: [PENDIENTE DE EJECUCION LOCAL]"
    fi

    if [[ "${rust_ready}" -eq 1 ]]; then
      run_suite "Rust" "${n_val}" "${ROOT_DIR}/benchmarks/rust/target/release/matmul" "${n_val}"
    else
      echo ">>> Rust: [PENDIENTE DE EJECUCION LOCAL]"
    fi

    if [[ "${mojo_ready}" -eq 1 ]]; then
      run_suite "Mojo" "${n_val}" "${ROOT_DIR}/benchmarks/mojo/matmul" "${n_val}"
    else
      echo ">>> Mojo: [PENDIENTE DE EJECUCION LOCAL] (toolchain mojo no detectado en este host)"
    fi
  done

  echo ""
  echo "=================================================================="
  echo "Evidencia guardada en:"
  echo "  Log : ${LOG_FILE}"
  echo "  CSV : ${CSV_FILE}"
  echo "=================================================================="
}

# Pipeline sincrono con tee (evita race condition de exec > >(tee ...) al salir)
main "$@" 2>&1 | tee "${LOG_FILE}"
