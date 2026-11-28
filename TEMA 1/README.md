# Tema 1: Introducción a los Lenguajes y Compiladores

**Institución:** Universidad Nacional Experimental de Guayana (UNEG)  
**Coordinación:** Ingeniería en Informática  
**Asignatura:** Lenguajes y Compiladores  
**Docente:** Ing. Félix Márquez
**Período lectivo:** Trimestre 2026-II  

Esta carpeta contiene los entregables del grupo Binarios en Fuga correspondientes al Tema 1: el informe de investigación y el prototipo del Planteamiento 12, la solución del Reto Evaluado (*Puturu-ASM / Warao-Bin*), la presentación de defensa y el registro del video en Google Drive.

## Integrantes

**Grupo:** Binarios en Fuga  
**Eslogan:** "Si compila, corremos. Si no, también."

| Nombre | C.I. | Sección |
|---|---:|---:|
| Jose Miserol **(Líder)** | 24.482.932 | 1 |
| Franklyn Quintero | 30.932.462 | 2 |
| Jesús Guzmán | 30.857.207 | 1 |
| Yoryelis Ocando | 31.074.651 | 1 |

## Planteamiento 12

El grupo seleccionó el Planteamiento 12 de la sección 9 del enunciado: estudiar cómo es posible emplear un modelo de lenguaje (LLM) para generar código binario Linux x86_64 a partir de una instrucción escrita en una lengua indígena como el pemón o el warao. A partir de este caso se trabajan los contenidos del Tema 1, entre ellos la jerarquía de Chomsky, la diferencia entre el análisis léxico determinista y la tokenización BPE, los Diagramas T, la compilación asistida por inteligencia artificial y la verificación de binarios.

![Idea central: de lengua indígena a binario ELF64 verificado](./Assets/diagramas/png/fig4_idea_central.png)

En lugar de pedirle al modelo bytes de código máquina directamente, el prototipo divide el proceso en cuatro fases coordinadas por un orquestador en Python. Primero se ejecuta un anclaje léxico determinista que normaliza diéresis y signos de alargamiento vocal y extrae numerales y primitivas desde [`Codigos/lexicon.json`](./Codigos/lexicon.json) sin fragmentar expresiones compuestas como *mia toukin* (cinco). En la segunda fase, el modelo genera ensamblador NASM a temperatura `0,0` bajo la gramática libre de contexto [`Codigos/nasm_subset.gbnf`](./Codigos/nasm_subset.gbnf). En la tercera fase se comprueba la conformidad gramatical, se aplica una lista blanca de llamadas al sistema que solo admite `sys_write` (`rax = 1`) y `sys_exit` (`rax = 60`) con valores constantes y se compila con `nasm` y `ld`; si se produce algún error o advertencia, el mensaje de `stderr` regresa a la fase anterior hasta un máximo de tres intentos. Finalmente, la cuarta fase audita las cabeceras y el desensamblado con `readelf` y `objdump`, verifica los bytes de `.text` frente a un ELF64 construido manualmente y ejecuta el binario con límites de CPU y tiempo.

![Pipeline neuro-simbólico en cuatro fases](./Assets/diagramas/png/fig1_pipeline_neurosimbolico.png)

En las pruebas realizadas, tanto la frase en pemón (*"Saköne da'rö seurawöne konekakö; wakü mayinton rë:mato; yiwarana."*) como su equivalente en warao generaron ejecutables ELF64 válidos que imprimen `2 + 3 = 5` con código de salida cero y cuyos 55 bytes de `.text` coinciden byte a byte con la codificación manual en Python. Como complemento, una simulación didáctica de BPE a nivel de bytes con 80 fusiones sobre un corpus de inglés y español obtuvo una fertilidad de 1,44 tokens por palabra en inglés, 2,00 en español, 5,67 en warao (3,92 veces el inglés) y 6,71 en pemón (4,65 veces el inglés), lo que explica la necesidad de realizar anclaje léxico antes de consultar al modelo.

## Reto evaluado

Conforme a la sección 9.1 del enunciado, se resolvió un único reto evaluado: el planteado en la sección 7.7 sobre proponer un reto altruista orientado a atender un problema de la humanidad. La propuesta, titulada *Puturu-ASM / Warao-Bin*, se desarrolla en la sección 5 del informe y está implementada en [`Codigos/puturu_cli.py`](./Codigos/puturu_cli.py).

Se trata de una herramienta de línea de comandos con enfoque educativo que intercepta los errores en inglés de `nasm` y `ld`, los clasifica mediante reglas deterministas y devuelve una explicación glosada en pemón o warao, una nota técnica en español y una sugerencia de corrección. Si un error no coincide con las categorías catalogadas y se proporciona un modelo auxiliar, el módulo puede consultar a un LLM a temperatura `0,0`. Tal como establece la guía de evaluación, este reto se entrega únicamente en el informe y en el código fuente, fuera del video de defensa.

## Contenido de la carpeta

| Entregable | Archivo o carpeta | Descripción |
|---|---|---|
| Informe de investigación | [`Tema 1 - Informe de Investigacion - Planteamiento 12 - Binarios en Fuga.docx`](./Tema%201%20-%20Informe%20de%20Investigacion%20-%20Planteamiento%2012%20-%20Binarios%20en%20Fuga.docx) | Desarrollo completo del Planteamiento 12 bajo normas APA y sección 5 dedicada al Reto Evaluado. |
| Presentación | [`Tema 1 - Presentacion - Planteamiento 12 - Binarios en Fuga.pdf`](./Tema%201%20-%20Presentacion%20-%20Planteamiento%2012%20-%20Binarios%20en%20Fuga.pdf) | Material visual de apoyo en 17 diapositivas para la defensa grabada. |
| Código fuente y pruebas | [`Codigos/`](./Codigos/README.md) | Orquestador ELF64, gramática GBNF, glosario, simulación BPE, ELF manual, *Puturu-ASM* y 25 pruebas automáticas. |
| Diagramas y fórmulas | [`Assets/`](./Assets/) | Figuras del pipeline, bucle de reparación, Diagramas T y ecuaciones en HTML y PNG. |
| Video de defensa | Sección [Video de defensa](#video-de-defensa) | Registro del archivo único en Google Drive con las cuatro exposiciones del Planteamiento 12. |

## Video de defensa

El video integrado con las intervenciones individuales de los cuatro integrantes sobre el Planteamiento 12 se aloja en Google Drive con permiso de lectura para el docente.

**Enlace en Google Drive:** [Video de defensa - Tema 1 (Binarios en Fuga)](https://drive.google.com/file/d/1TmI1o9FKfIkL7R0ts5zKiTuZUe6fUjUv/view?usp=sharing)

## Ejecución y verificación

El código utiliza únicamente la biblioteca estándar de Python 3. Para ensamblar, enlazar y ejecutar los binarios ELF64 se requiere Linux x86_64 con `nasm` y `binutils` (`sudo apt install nasm binutils`). En Windows o macOS es posible ejecutar el anclaje léxico, la simulación BPE, el generador ELF manual, el modo `--stderr` de *Puturu-ASM* y las 19 pruebas independientes de plataforma.

Desde el directorio `TEMA 1/Codigos`, los comandos principales de verificación son los siguientes:

```bash
# Pipeline completo en pemón (Linux x86_64 con nasm y ld)
python3 indigenous_to_elf64.py --lang pemon --out build_pemon \
  --text "Saköne da'rö seurawöne konekakö; wakü mayinton rë:mato; yiwarana."
./build_pemon/program

# Diagnóstico bilingüe del Reto Evaluado (compatible con cualquier sistema)
python3 puturu_cli.py --lang pemon \
  --stderr "programa.asm:4: error: invalid combination of opcode and operands"

# Simulación de fertilidad BPE y generación manual del ELF64
python3 bpe_fertility.py --merges 80
python3 handmade_elf.py hecho_a_mano

# Suite completa de 25 pruebas automáticas
python3 -m unittest discover -s tests -v
```

El detalle de cada archivo, los ejemplos en warao y la conexión con `llama-server` se encuentran documentados en [`Codigos/README.md`](./Codigos/README.md).

## Alcance y limitaciones

En esta entrega el flujo no se evaluó contra un servidor LLM en vivo: cuando no se indica `--llm-url`, el orquestador emplea un adaptador determinista de referencia acotado a la suma de dos numerales con resultado menor o igual que `9`. El conector HTTP en [`Codigos/llm_backends.py`](./Codigos/llm_backends.py) cuenta con verificación de contrato mediante pruebas simuladas, pero su evaluación con un modelo real queda pendiente como trabajo futuro.

El vocabulario de `lexicon.json` y las glosas de `puturu_cli.py` se elaboraron a partir de fuentes bibliográficas publicadas (Armellada, Barral y Romero-Figueroa) y aún no cuentan con validación de hablantes nativos ni de docentes de Educación Intercultural Bilingüe.

Por último, la auditoría estática restringe el número de llamada al sistema cargado en `rax` (`1` y `60`), pero no inspecciona las direcciones de memoria en `rsi` ni la longitud en `rdx`. Para ejecutar código generado por un modelo de lenguaje real en un entorno abierto sería necesario aislar el binario mediante `seccomp`, contenedores o WebAssembly.
