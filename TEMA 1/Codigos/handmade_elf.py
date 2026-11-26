#!/usr/bin/env python3
"""
handmade_elf.py
Escribe a mano (solo con `struct`) un ejecutable ELF64 x86_64 valido, SIN nasm ni ld.
Sirve como demostracion didactica de la estructura Elf64_Ehdr / Elf64_Phdr y como
referencia independiente para verificar la salida de nasm+ld (ver tests).

Programa: imprime "<Etiqueta>: a + b = c\\n" (c de un digito) y termina con exit(0).
"""
from __future__ import annotations

import os
import struct
import sys
from pathlib import Path
from typing import Tuple

BASE_TEXT = 0x401000
BASE_DATA = 0x402000
PAGE = 0x1000


def _mov_r32_imm(reg: int, imm: int) -> bytes:
    return bytes([0xB8 + reg]) + struct.pack("<I", imm)


def encode_program(a: int, b: int, label: str) -> Tuple[bytes, bytes]:
    """Devuelve (.text, .data) codificados a mano. Registros: eax=0 edx=2 ebx=3 esi=6 edi=7."""
    header = f"{label}: {a} + {b} = ".encode()
    data = header + bytes([0x30, 10])  # msg + digit + '\n'
    digit_va = BASE_DATA + len(header)
    msg_va = BASE_DATA

    t = bytearray()
    t += _mov_r32_imm(0, a)  # mov eax, a
    t += _mov_r32_imm(3, b)  # mov ebx, b
    t += bytes([0x48, 0x01, 0xD8])  # add rax, rbx
    t += bytes([0x04, 0x30])  # add al, 0x30
    next_ip = BASE_TEXT + len(t) + 6
    t += bytes([0x88, 0x05]) + struct.pack("<i", digit_va - next_ip)  # mov [rip+d], al
    t += _mov_r32_imm(0, 1)  # mov eax, 1  (sys_write)
    t += _mov_r32_imm(7, 1)  # mov edi, 1  (stdout)
    next_ip = BASE_TEXT + len(t) + 7
    t += bytes([0x48, 0x8D, 0x35]) + struct.pack("<i", msg_va - next_ip)  # lea rsi,[rip+d]
    t += _mov_r32_imm(2, len(data))  # mov edx, len
    t += bytes([0x0F, 0x05])  # syscall
    t += _mov_r32_imm(0, 60)  # mov eax, 60 (sys_exit)
    t += bytes([0x48, 0x31, 0xFF])  # xor rdi, rdi
    t += bytes([0x0F, 0x05])  # syscall
    return bytes(t), data


def build_elf64(text: bytes, data: bytes) -> bytes:
    """ELF64 ET_EXEC con dos PT_LOAD (R-X en 0x401000, RW- en 0x402000)."""
    ehsize, phentsize, phnum = 64, 56, 2
    text_off, data_off = PAGE, 2 * PAGE  # congruentes con la VA modulo 0x1000
    ehdr = (
        b"\x7fELF"
        + bytes([2, 1, 1, 0]) + bytes(8)  # clase64, little-endian, version 1, ABI SysV
        + struct.pack("<HHIQQQIHHHHHH", 2, 0x3E, 1, BASE_TEXT, ehsize, 0, 0, ehsize, phentsize, phnum, 0, 0, 0)
    )
    ph_text = struct.pack("<IIQQQQQQ", 1, 5, text_off, BASE_TEXT, BASE_TEXT, len(text), len(text), PAGE)
    ph_data = struct.pack("<IIQQQQQQ", 1, 6, data_off, BASE_DATA, BASE_DATA, len(data), len(data), PAGE)
    img = bytearray(ehdr + ph_text + ph_data)
    assert len(ehdr) == 64
    img += bytes(text_off - len(img)) + text
    img += bytes(data_off - len(img)) + data
    return bytes(img)


def write_executable(path: Path, a: int, b: int, label: str = "Pemon") -> Path:
    text, data = encode_program(a, b, label)
    path.write_bytes(build_elf64(text, data))
    os.chmod(path, 0o755)
    return path


if __name__ == "__main__":
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "hecho_a_mano")
    write_executable(out, 2, 3)
    print(f"Escrito {out} ({out.stat().st_size} bytes). Pruebe: ./{out}  |  readelf -h {out}")
