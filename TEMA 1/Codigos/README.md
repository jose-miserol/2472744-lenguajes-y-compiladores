# Código fuente · Tema 1 (Planteamiento 12)

**Grupo:** Binarios en Fuga · **Asignatura:** Lenguajes y Compiladores (UNEG, 2026-II)  
**Docente:** Ing. Félix Márquez, MSc.

Prototipo en Python 3 (sin dependencias externas) que implementa una arquitectura
neuro-simbólica para traducir instrucciones en pemón y warao a binarios
ejecutables ELF64 nativos de Linux x86_64.

![Idea central: del idioma indígena al binario ELF64](../Assets/diagramas/png/fig4_idea_central.png)

## Cómo funciona la arquitectura

El flujo separa la flexibilidad probabilística del modelo de lenguaje de las
garantías formales del compilador. En lugar de pedir bytes binarios crudos al
LLM, el orquestador encadena cuatro fases:

1. **Anclaje léxico (determinista):** normaliza diacríticos y extrae numerales y
   primitivas desde `lexicon.json` en orden de aparición.
2. **Síntesis restringida (probabilística acotada):** guía al modelo con la
   gramática `nasm_subset.gbnf` (temperatura `0.0`) para emitir solo un
   subconjunto seguro de ensamblador NASM.
3. **Verificación y compilación (determinista con reparación):** valida la
   conformidad gramatical, aplica una lista blanca de llamadas al sistema
   (`sys_write` y `sys_exit`), ensambla con `nasm` y enlaza con `ld`. Si ocurre
   un error o advertencia, reenvía `stderr` al modelo hasta tres veces.
4. **Auditoría binaria (determinista):** inspecciona cabeceras y desensamblado
   con `readelf` y `objdump`, y ejecuta el binario con límites de CPU y tiempo.

## Archivos del proyecto

Cada módulo cumple una responsabilidad acotada y puede ejecutarse o probarse de
forma independiente:

| Archivo | Descripción |
|---|---|
| [`indigenous_to_elf64.py`](indigenous_to_elf64.py) | Orquestador completo: anclaje, validación gramatical, auditoría estática de syscalls, `nasm` + `ld`, bucle de reparación y auditoría binaria. |
| [`lexicon.json`](lexicon.json) | Glosario morfológico pemón y warao (numerales y primitivas). Pendiente de validación por hablantes nativos. |
| [`nasm_subset.gbnf`](nasm_subset.gbnf) | Gramática libre de contexto en formato GBNF para restringir a `llama.cpp` a un subconjunto seguro de NASM x86_64. |
| [`llm_backends.py`](llm_backends.py) | Adaptador HTTP opcional para conectar un servidor local `llama-server` (`POST /completion` con `grammar` y `temperature=0.0`). |
| [`handmade_elf.py`](handmade_elf.py) | Generador didáctico de un ejecutable ELF64 escrito a mano con `struct`, sin `nasm` ni `ld`, usado como referencia independiente. |
| [`bpe_fertility.py`](bpe_fertility.py) | Simulación reproducible de BPE a nivel de bytes para medir fertilidad de tokenización en inglés, español, warao y pemón. |
| [`puturu_cli.py`](puturu_cli.py) | **RETO EVALUADO:** herramienta educativa (*Puturu-ASM / Warao-Bin*) que traduce errores de `nasm` y `ld` a mensajes glosados en pemón o warao. |
| [`tests/test_pipeline.py`](tests/test_pipeline.py) | Suite de 25 pruebas automáticas (anclaje, gramática, bypass de auditoría, advertencias de `ld`, contrato LLM, BPE, ELF64 y *Puturu-ASM*). |

## Requisitos

El código solo utiliza la biblioteca estándar de Python 3. Para ensamblar,
enlazar y ejecutar binarios ELF64 nativos necesitas un entorno Linux x86_64 con
`nasm` y `binutils`:

```bash
sudo apt install nasm binutils
```

En Windows o macOS puedes ejecutar sin herramientas externas la fase de anclaje
(`--ground-only`), la simulación BPE, el analizador `puturu_cli.py --stderr`, la
generación binaria de `handmade_elf.py` y las 19 pruebas independientes de
plataforma.

## Uso rápido

Ubícate dentro de esta carpeta (`TEMA 1/Codigos/`) y ejecuta cualquiera de los
flujos disponibles:

```bash
# 1. Solo Fase 1: normalización y anclaje léxico
python3 indigenous_to_elf64.py --lang pemon --ground-only \
  --text "Saköne da'rö seurawöne konekakö; wakü mayinton rë:mato; yiwarana."

# 2. Pipeline completo (pemón -> NASM -> ELF64 ejecutable)
python3 indigenous_to_elf64.py --lang pemon --out build_pemon \
  --text "Saköne da'rö seurawöne konekakö; wakü mayinton rë:mato; yiwarana."
./build_pemon/program          # Salida: Pemon: 2 + 3 = 5

# 3. Pipeline completo en warao
python3 indigenous_to_elf64.py --lang warao --out build_warao \
  --text "manamo dijanamo takitane yakera dibukitane"
./build_warao/program          # Salida: Warao: 2 + 3 = 5

# 4. Con un LLM local (llama.cpp) restringido por gramática GBNF
llama-server -m modelo.gguf --port 8080 &
python3 indigenous_to_elf64.py --lang pemon --llm-url http://127.0.0.1:8080 \
  --text "Saköne da'rö seurawöne konekakö; wakü mayinton rë:mato; yiwarana."

# 5. Verificación independiente: ELF64 construido a mano (sin nasm ni ld)
python3 handmade_elf.py hecho_a_mano && ./hecho_a_mano

# 6. Simulación reproducible de fertilidad BPE
python3 bpe_fertility.py --merges 80

# 7. RETO EVALUADO: diagnóstico bilingüe de errores de ensamblado
python3 puturu_cli.py --lang pemon --asm programa.asm
python3 puturu_cli.py --lang warao --stderr "p.asm:4: error: invalid combination of opcode and operands"

# 8. Ejecutar las 25 pruebas automáticas
python3 -m unittest discover -s tests -v
```

## Alcance y límites

Conviene tener presentes tres límites explícitos de esta prueba de concepto:

- **Adaptador por defecto:** sin `--llm-url`, el orquestador usa un adaptador
  determinista de referencia (no un LLM real) acotado a la suma de dos numerales
  con resultado menor o igual que `9`. El adaptador `LlamaCppBackend` verifica
  su contrato HTTP en pruebas simuladas, pero no se evaluó contra un servidor
  real en esta entrega.
- **Validación lingüística:** el léxico de `lexicon.json` y las glosas de
  `puturu_cli.py` provienen de fuentes bibliográficas (Armellada, Barral y
  Romero-Figueroa) y requieren revisión con hablantes nativos y docentes de
  Educación Intercultural Bilingüe antes de usarse en el aula.
- **Seguridad en ejecución:** la auditoría estática restringe el número de
  llamada al sistema (`rax=1` y `rax=60`), pero no controla los punteros de
  memoria en `rsi`/`rdx`. Ejecutar código generado por modelos en producción
  requiere un *sandbox* aislado (como `seccomp`, contenedores o WebAssembly).
