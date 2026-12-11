// Multiplicacion densa de matrices N x N (nucleo explicito i-k-j)
// Lenguaje: Rust (Compilacion nativa LLVM, modelo de ownership y borrowing)
// Equivalencia algoritmica estricta: Vec<f64> plano 1D (row-major)

use std::env;
use std::process;
use std::ptr;
use std::time::Instant;

#[inline(never)]
fn barrera_optimizacion(val: f64) -> f64 {
    // Barrera compatible con rustc 1.63+ para impedir dead-code elimination del checksum
    unsafe { ptr::read_volatile(&val) }
}

fn inicializar_matrices(n: usize) -> (Vec<f64>, Vec<f64>) {
    let total = n * n;
    let mut a = vec![0.0_f64; total];
    let mut b = vec![0.0_f64; total];

    for i in 0..n {
        let fila_offset = i * n;
        for j in 0..n {
            let idx = fila_offset + j;
            a[idx] = ((i * 31 + j * 17) % 97) as f64 / 97.0;
            b[idx] = ((i * 13 + j * 29) % 89) as f64 / 89.0;
        }
    }
    (a, b)
}

#[inline(never)]
fn multiplicar_matrices(a: &[f64], b: &[f64], n: usize) -> Vec<f64> {
    let mut c = vec![0.0_f64; n * n];

    for (i, c_row) in c.chunks_exact_mut(n).enumerate() {
        let a_row = &a[i * n..(i + 1) * n];
        for (k, &a_ik) in a_row.iter().enumerate() {
            if a_ik != 0.0 {
                let b_row = &b[k * n..(k + 1) * n];
                for (c_val, &b_val) in c_row.iter_mut().zip(b_row.iter()) {
                    *c_val += a_ik * b_val;
                }
            }
        }
    }
    c
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let n: usize = if args.len() >= 2 {
        match args[1].parse::<usize>() {
            Ok(val) if val > 0 => val,
            _ => {
                eprintln!("Error: N debe ser un entero positivo.");
                process::exit(1);
            }
        }
    } else {
        200
    };

    let (a, b) = inicializar_matrices(n);

    let t_inicio = Instant::now();
    let c = multiplicar_matrices(&a, &b, n);
    let duracion = t_inicio.elapsed();

    let tiempo_ms = duracion.as_secs_f64() * 1000.0;
    let checksum: f64 = barrera_optimizacion(c.iter().sum());

    println!(
        "LANG=Rust N={} TIME_MS={:.4} CHECKSUM={:.6}",
        n, tiempo_ms, checksum
    );
}
