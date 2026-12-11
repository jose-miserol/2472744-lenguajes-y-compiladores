# Tema 2: Los lenguajes de programación

**Institución:** Universidad Nacional Experimental de Guayana (UNEG)  
**Coordinación:** Ingeniería en Informática  
**Asignatura:** Lenguajes y Compiladores  
**Docente:** Ing. Félix Márquez
**Período lectivo:** Trimestre 2026-II  

Esta carpeta contiene los entregables del grupo Binarios en Fuga correspondientes al Tema 2: el informe de la Asignación II con la matriz de paradigmas, el estudio morfológico y sintáctico con benchmarking de cuatro lenguajes, el DSL AERO-D para control de drones con sus dos escenarios operativos y el simulador 3D del reto *God Level*, la presentación de defensa, el código fuente, los diagramas y el registro de los videos.

## Integrantes

**Grupo:** Binarios en Fuga  
**Eslogan:** "Si compila, corremos. Si no, también."

| Nombre | C.I. | Sección |
|---|---:|---:|
| Jose Miserol **(Líder)** | 24.482.932 | 1 |
| Franklyn Quintero | 30.932.462 | 2 |
| Jesús Guzmán | 30.857.207 | 1 |
| Yoryelis Ocando | 31.074.651 | 1 |

## Actividad I: Análisis paradigmático y convergencia multiparadigma

El informe desarrolla los cinco ejes temáticos exigidos en la sección 3.1 del enunciado: el paradigma imperativo/estructural (estado explícito, secuenciación y mutabilidad), el orientado a objetos (encapsulamiento, polimorfismo y herencia frente a composición), el funcional (inmutabilidad, funciones de primer orden, evaluación perezosa y transparencia referencial), el lógico/declarativo (relaciones, unificación y cláusulas de Horn) y el emergente concurrente/actores (paso de mensajes y aislamiento de estado). Además de describir cada paradigma, la matriz documenta el fenómeno de la convergencia multiparadigma en ecosistemas modernos —abstracciones de costo cero y `Send`/`Sync` en Rust, POO con generadores y `asyncio` en Python, actores en BEAM delegando cómputo intensivo a Rust vía NIFs— y el costo que esta combinación traslada a la representación intermedia, la inferencia de tipos y el manejo de errores.

## Actividad II: Morfología, sintaxis EBNF y benchmarking (R, Python, Rust y Mojo)

Para contrastar filosofías de diseño con arquitecturas internas profundamente diferenciadas, se seleccionaron los cuatro entornos exigidos en la sección 3.2: R (interpretado, funcional y vectorizado), Python (interpretado de alto nivel, con las penalizaciones del GIL), Rust (compilado de sistemas con modelo de propiedad y seguridad de memoria) y Mojo (compilado vía MLIR y LLVM con sintaxis de Python y sin recolector de basura). El análisis morfológico detalla las palabras reservadas, las reglas de identificadores, los literales soportados y el tratamiento de elementos irrelevantes —incluyendo la indentación significativa frente a delimitadores explícitos—, con el contraste entre la tokenización determinista por AFD de un compilador y la tokenización estadística BPE de los modelos de lenguaje sobre la expresión real `a[i_offset + k]`. El análisis sintáctico documenta mediante notación formal la jerarquía de las estructuras de control esenciales (bucles, condicionales y subprogramas) y la gramática EBNF conforme a ISO/IEC 14977:1996, que converge en un mismo árbol sintáctico abstracto.

Para comparar en igualdad de condiciones se implementó el mismo núcleo escalar de multiplicación densa de matrices (`matmul` en orden `i-k-j`) sobre arreglos planos 1D en disposición *row-major*, excluyendo bibliotecas nativas como `%*%` en R o NumPy en Python. Las cuatro implementaciones se midieron en el mismo entorno (Intel Xeon de 1 vCPU con caché L2 de `2 MiB`, `4 GB` de RAM, Ubuntu 24.04.5 LTS) bajo afinidad de un solo núcleo (`taskset -c 0`), con corridas de calentamiento, mediana e IQR y medición de RSS pico con GNU `/usr/bin/time`.

En $N = 200$ (`2` calentamientos + `10` corridas), Rust 1.75.0 (`-O3`, LTO) registró `1.68 ms` (IQR `0.05 ms`, RSS `2.86 MiB`), Mojo 1.2.0 `19.35 ms` (`16.0×` más rápido que Python y `11.5×` detrás de Rust), Python 3.12.3 `310.15 ms` (`184.5×` más lento que Rust) y GNU R 4.3.3 `601.50 ms` (`357.8×`). Al escalar a $N = 500$ (`1` calentamiento + `5` corridas, desbordando la caché L2), las medianas fueron `29.25 ms` en Rust, `316.15 ms` en Mojo (`10.8×` detrás de Rust), `4,936.21 ms` en Python (`168.8×`) y `9,448.00 ms` en R (`323.0×`). Todas las corridas produjeron exactamente el mismo *checksum* IEEE 754: `1957209.707170` para $N=200$ y `30580031.744468` para $N=500$. La evidencia cruda queda en [`Codigo/benchmarks/results/`](./Codigo/benchmarks/results/), incluida la comparativa conjunta del Host (`benchmark_cuatro_lenguajes_host2.json`).

![Benchmark comparativo de los cuatro lenguajes](./Assets/diagramas/png/01_benchmark_cuatro_lenguajes.png)

## Actividad III: DSL AERO-D y reto *God Level* (simulador 3D)

Asumiendo el rol de diseñadores de lenguajes, el grupo especificó **AERO-D** (*Autonomous Execution & Routing Operations for Drones*), un DSL de alto nivel para supervisión autónoma de drones en un entorno ciberfísico simulado con los cinco subsistemas exigidos por el enunciado: propulsión BLDC, navegación IMU/GNSS/LiDAR, batería LiPo, sensores de proximidad y carga útil con baliza. El lenguaje define formalmente su alfabeto y reglas léxicas con 37 palabras reservadas —incluidas las primitivas obligatorias `armar_motores`, `despegar`, `mover_a`, `leer_altitud`, `leer_bateria`, `distancia_obstaculo`, `activar_retorno_base` y `liberar_carga`—, un *front-end* con analizador léxico AFD de frontera negativa sobre sufijos físicos (`%`, `m`, `s`, `V`, `C`), una gramática estrictamente LL(1) de 19 reglas en EBNF con cierres explícitos (`fin_si`, `fin_mientras`, `fin_repetir`) que elimina el *dangling else*, y un analizador semántico dimensional que bloquea errores físicos como `despegar(18%)` o `3.5m + 18%` antes de armar motores.

La viabilidad se demuestra con los dos programas operativos exigidos: el Escenario A ([`escenario_a.aerod`](./Codigo/dsl/escenario_a.aerod)) de evasión dinámica de obstáculos con umbral `< 3.5 m` y prioridad absoluta de retorno a base cuando la batería cae por debajo del `18 %`, y el Escenario B ([`escenario_b.aerod`](./Codigo/dsl/escenario_b.aerod)) de misión de entrega en entorno variable con verificación previa de condiciones y plan alterno. La suite [`verify_dsl.py`](./Codigo/dsl/verify_dsl.py) valida `30/30` pruebas léxicas, `14/14` semánticas (`4` válidas y `10` rechazos), `19/19` ramas de cobertura (`A1–A10` y `B1–B9`) y `1.000` trayectorias *property-based* (500 por escenario, semilla `202602`), garantizando aterrizaje en `z = 0.0 m` y motores desarmados.

Como solución al **reto *God Level*** de la sección 3.3, [`simulador_3d.html`](./Codigo/dsl/simulador_3d.html) integra una escena 3D en Three.js r128 con un intérprete AERO-D en vivo (paridad diferencial `8/8` frente a Python en los escenarios oficiales), visor de tokens y AST, inyección interactiva de fallos de batería, obstáculos e IMU y telemetría en tiempo real de los cinco subsistemas.

![Pipeline del intérprete AERO-D](./Assets/diagramas/png/03_pipeline_aerod.png)

## Contenido de la carpeta

| Entregable | Archivo o carpeta | Descripción |
|---|---|---|
| Informe de investigación | [`Tema 2 - Informe de Investigacion - Binarios en Fuga.pdf`](./Tema%202%20-%20Informe%20de%20Investigacion%20-%20Binarios%20en%20Fuga.pdf) | Entregable PDF de alta calidad tipográfica con resumen, introducción, desarrollo de las tres actividades, conclusiones y referencias en normas APA. |
| Informe (fuente Word) | [`Tema 2 - Informe de Investigacion - Binarios en Fuga.docx`](./Tema%202%20-%20Informe%20de%20Investigacion%20-%20Binarios%20en%20Fuga.docx) | Versión editable del mismo informe. |
| Presentación | [`Tema 2 - Presentacion - Binarios en Fuga.pptx`](./Tema%202%20-%20Presentacion%20-%20Binarios%20en%20Fuga.pptx) | Material visual de apoyo para la defensa grabada, con los cuatro diagramas integrados. |
| Código fuente y pruebas | [`Codigo/`](./Codigo/) | Benchmarks de R, Python, Rust y Mojo con orquestador multi-N, verificador del DSL AERO-D, escenarios `.aerod` y simulador 3D. |
| Diagramas y figuras | [`Assets/`](./Assets/) | Cuatro figuras técnicas en HTML y PNG (benchmark, AST, pipeline AERO-D y máquina de estados de seguridad). |
| Video de defensa | Sección [Video de defensa](#video-de-defensa) | Registro de las cuatro exposiciones individuales en Google Drive. |

## Video de defensa

Conforme a la Fase II del protocolo de entrega, cada integrante defiende el proyecto de forma individual en un recurso audiovisual de máximo 10 minutos, con el rostro visible en primer plano o en recuadro y audio de nitidez acústica. Cada participante justifica una de las actividades asignadas, explica el funcionamiento lógico-sintáctico de su código y responde a las implicaciones del compilador frente al lenguaje seleccionado.

**Enlaces en Google Drive:** pendientes de publicación por integrante.

## Ejecución y verificación

Los benchmarks requieren Linux o macOS con `bash` 3.2+, `Rscript` (4.2+), `python3` (3.11+), `rustc` (1.63+, edición 2021) y, para completar la fila `N/D` de las tablas del informe, Mojo 1.2+ instalado vía `uv` o `pixi` (<https://mojolang.org/install/>). El verificador del DSL y el simulador 3D solo necesitan Python 3 y un navegador; el simulador carga Three.js r128 desde cdnjs.

Desde el directorio `TEMA 2/Codigo`, los comandos principales de verificación son los siguientes:

```bash
# Benchmark multi-escala de los cuatro lenguajes (1 warmup, 5 corridas + baseline RSS + CSV)
./benchmarks/run_benchmarks.sh 200,500 1 5

# Instalar Mojo 1.2+ (opcional; solo para completar las tablas del informe)
curl -LsSf https://astral.sh/uv/install.sh | sh
uv venv .venv-mojo && source .venv-mojo/bin/activate
uv pip install mojo && mojo --version

# Suite del DSL: 30 pruebas léxicas + 14 semánticas + 19 ramas + 1000 PBT
python3 dsl/verify_dsl.py
```

Para abrir el simulador 3D, desde `TEMA 2`:

```bash
python3 -m http.server 8000
# http://localhost:8000/Codigo/dsl/simulador_3d.html
```

El detalle de cada implementación y de los resultados multi-N se encuentra en [`Codigo/benchmarks/`](./Codigo/benchmarks/) y en la evidencia de [`Codigo/benchmarks/results/`](./Codigo/benchmarks/results/).

## Alcance y limitaciones

La Sección 4 (pág. 8) del enunciado menciona de forma breve "Zig/JavaScript" y "control de microredes", mientras que las Secciones 3.2 y 3.3 especifican de forma completa **R, Python, Rust y Mojo** y el **DSL para control de drones** con cinco subsistemas y Escenarios A y B. Este repositorio y el informe siguen las Secciones 3.2 y 3.3.

Los resultados comparativos del Host 2 se obtuvieron en un mismo servidor bajo `taskset -c 0`, confirmando paridad aritmética IEEE 754 exacta en las 40 corridas de $N = 200$ y las 20 de $N = 500$. En la implementación evaluada de `matmul.mojo`, el bucle interno emitió la instrucción FMA escalar `vfmadd213sd` sin vectorización SIMD empaquetada, lo que explica que Mojo 1.2.0 quede `11.5×` detrás de Rust en $N = 200$ y `10.8×` en $N = 500$; este comportamiento corresponde a la implementación medida y no a un límite teórico del lenguaje. En entornos sin Mojo instalado, las tablas 1 y 2 conservan la fila `N/D`, con las instrucciones de compilación descritas arriba.

El simulador carga Three.js r128 desde cdnjs; para operarlo 100 % sin conexión basta guardar `three.min.js` en `Codigo/dsl/vendor/three.r128.min.js`. La validación estática completa de tipos y unidades físicas y las 1.000 corridas PBT residen en [`verify_dsl.py`](./Codigo/dsl/verify_dsl.py), mientras que el ejecutor en JavaScript replica la semántica de los escenarios oficiales con paridad `8/8`.

Queda pendiente como Fase I de la entrega inicializar el repositorio en el remoto del equipo y registrar *commits* reales firmados por cada uno de los cuatro integrantes, distribuidos por módulo: José Miserol (Actividad I y estructura del informe), Franklyn Quintero (Actividad II-A: algoritmo común, léxico, EBNF y AST), Jesús Guzmán (Actividad II-B: benchmarking multi-escala y evidencia) y Yoryelis Ocando (Actividad III: DSL). Antes de comprimir o subir deben limpiarse los artefactos compilados (`benchmarks/rust/target`, `benchmarks/mojo/matmul`).
