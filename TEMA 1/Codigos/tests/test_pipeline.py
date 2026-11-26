"""Pruebas del prototipo. Ejecutar:  python3 -m unittest discover -s tests -v   (desde codigo/)"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import bpe_fertility as bpe
import handmade_elf as hm
import indigenous_to_elf64 as ie
import llm_backends as lb
import puturu_cli as pc

PEMON = "Saköne da'rö seurawöne konekakö; wakü mayinton rë:mato; yiwarana."
WARAO = "manamo dijanamo takitane yakera dibukitane"
IS_LINUX = sys.platform.startswith("linux")
HAS_TOOLS = IS_LINUX and all(shutil.which(t) for t in ("nasm", "ld", "objcopy"))


class TestGrounding(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(ie.normalize_indigenous_text("Saköne  Rë:mato"), "sakone remato")
        self.assertEqual(ie.normalize_indigenous_text("da’rö"), "da'ro")

    def test_pemon_numerals_in_order(self):
        g = ie.ground_indigenous_prompt(PEMON, "pemon")
        self.assertEqual([v for _, v in g["extracted_numerals"]], [2, 3])
        self.assertIn("SYS_WRITE", [op for _, op in g["extracted_primitives"]])

    def test_compound_numeral_not_split(self):
        g = ie.ground_indigenous_prompt("mia toukin da'ro toukin", "pemon")
        self.assertEqual([v for _, v in g["extracted_numerals"]], [5, 1])

    def test_warao(self):
        g = ie.ground_indigenous_prompt(WARAO, "warao")
        self.assertEqual([v for _, v in g["extracted_numerals"]], [2, 3])

    def test_bad_language(self):
        with self.assertRaises(ValueError):
            ie.ground_indigenous_prompt("x", "klingon")


class TestGrammarAndAudit(unittest.TestCase):
    def _asm(self, lang, text):
        g = ie.ground_indigenous_prompt(text, lang)
        return ie.default_constrained_llm_stub("", g)

    def test_stub_conforms_and_passes_audit(self):
        for lang, text in (("pemon", PEMON), ("warao", WARAO)):
            asm = self._asm(lang, text)
            self.assertTrue(ie.grammar_conformance(asm)[0], asm)
            self.assertTrue(ie.static_safety_audit(asm)[0])

    def test_grammar_rejects_forbidden(self):
        bad = "section .text\nglobal _start\n_start:\n    int 0x80\n"
        self.assertFalse(ie.grammar_conformance(bad)[0])

    def test_audit_blocks_execve(self):
        asm = "section .text\nglobal _start\n_start:\n    mov rax, 59\n    syscall\n"
        self.assertFalse(ie.static_safety_audit(asm)[0])

    def test_audit_blocks_al_bypass(self):
        # mov al, 60 no fija rax completo: no debe aprobarse como sys_exit
        asm = "section .text\nglobal _start\n_start:\n    mov al, 60\n    syscall\n"
        self.assertFalse(ie.static_safety_audit(asm)[0])

    def test_audit_blocks_second_syscall_without_reset(self):
        asm = "section .text\nglobal _start\n_start:\n    mov rax, 1\n    syscall\n    syscall\n"
        self.assertFalse(ie.static_safety_audit(asm)[0])

    def test_audit_blocks_syscall_after_label(self):
        asm = "section .text\nglobal _start\n_start:\n    mov rax, 60\nl:\n    syscall\n"
        self.assertFalse(ie.static_safety_audit(asm)[0])

    def test_audit_accepts_leading_zero_and_blocks_bad(self):
        ok_asm = "section .text\nglobal _start\n_start:\n    mov rax, 01\n    syscall\n    mov rax, 060\n    syscall\n"
        bad_asm = "section .text\nglobal _start\n_start:\n    mov rax, 059\n    syscall\n"
        self.assertTrue(ie.grammar_conformance(ok_asm)[0])
        self.assertTrue(ie.static_safety_audit(ok_asm)[0])
        self.assertFalse(ie.static_safety_audit(bad_asm)[0])

    def test_audit_blocks_eax_bypass(self):
        asm = "section .text\nglobal _start\n_start:\n    mov rax, 1\n    mov eax, 59\n    syscall\n"
        self.assertFalse(ie.static_safety_audit(asm)[0])

    def test_audit_rejects_disallowed_section(self):
        asm = "section .rodata\n    x db 1\nsection .text\nglobal _start\n_start:\n    mov rax, 60\n    syscall\n"
        self.assertFalse(ie.static_safety_audit(asm)[0])

    def test_ld_warning_triggers_retry_and_fails(self):
        def fake_run(cmd, **kwargs):
            if cmd[0] == "nasm":
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")
            if cmd[0] == "ld":
                return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="ld: warning: cannot find entry symbol _start")
            raise AssertionError(f"Comando inesperado: {cmd}")

        with tempfile.TemporaryDirectory() as td:
            with mock.patch.object(ie.shutil, "which", return_value="/usr/bin/fake"), \
                 mock.patch.object(ie.subprocess, "run", side_effect=fake_run):
                res = ie.compile_and_audit(PEMON, "pemon", max_retries=2, work_dir=Path(td), run_binary=False)
        self.assertFalse(res.success)
        self.assertEqual(res.attempts, 2)
        self.assertTrue(any("cannot find entry symbol _start" in d for d in res.diagnostics))

    def test_llama_cpp_backend_contract(self):
        captured = {}

        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

        def fake_urlopen(req, timeout=None):
            captured["url"] = req.full_url
            captured["body"] = json.loads(req.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResp(json.dumps({"content": "section .text\nglobal _start\n_start:\n    mov rax, 60\n    syscall\n"}).encode("utf-8"))

        backend = lb.LlamaCppBackend("http://127.0.0.1:8080/", ie.NASM_GBNF_GRAMMAR, n_predict=256, timeout=30)
        with mock.patch.object(lb.urllib.request, "urlopen", side_effect=fake_urlopen):
            out = backend("PROMPT", {})
        self.assertEqual(captured["url"], "http://127.0.0.1:8080/completion")
        self.assertEqual(captured["body"]["temperature"], 0.0)
        self.assertEqual(captured["body"]["n_predict"], 256)
        self.assertEqual(captured["body"]["grammar"], ie.NASM_GBNF_GRAMMAR)
        self.assertEqual(captured["timeout"], 30)
        self.assertIn("syscall", out)

    def test_puturu_cli_categories_and_llm_fallback(self):
        samples = [
            ("t.asm:4: error: invalid combination of opcode and operands", "INVALID_OPERANDS", 4),
            ("t.asm:5: error: symbol `nada' not defined", "UNDEFINED_SYMBOL", 5),
            ("ld: warning: cannot find entry symbol _start", "MISSING_ENTRY_START", None),
            ("t.asm:6: error: comma, colon, decorator or end of line expected", "PARSE_ERROR", 6),
        ]
        for err, cat, line in samples:
            for lang in ("pemon", "warao"):
                fb = pc.translate_compiler_error(err, "", lang)
                self.assertEqual((fb.error_category, fb.line_number), (cat, line))
        fb_unk = pc.translate_compiler_error("mystery failure", "", "pemon")
        self.assertEqual(fb_unk.error_category, "UNCLASSIFIED")
        fb_llm = pc.translate_compiler_error("mystery failure", "mov rax, 1", "warao", llm_refiner=lambda p, t: f"T={t}")
        self.assertEqual(fb_llm.error_category, "LLM_ASSISTED")
        self.assertEqual(fb_llm.indigenous_explanation, "T=0.0")


class TestHandmadeElf(unittest.TestCase):
    def test_header_fields(self):
        text, data = hm.encode_program(2, 3, "Pemon")
        img = hm.build_elf64(text, data)
        self.assertEqual(img[:4], b"\x7fELF")
        self.assertEqual(img[4:7], bytes([2, 1, 1]))
        self.assertEqual(len(text), 55)
        self.assertEqual(len(data), 17)

    @unittest.skipUnless(IS_LINUX, "requiere kernel Linux x86_64")
    def test_runs(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent) as td:
            p = hm.write_executable(Path(td, "x"), 2, 3, "Pemon")
            r = subprocess.run([str(p)], capture_output=True, text=True, timeout=5)
            self.assertEqual((r.returncode, r.stdout), (0, "Pemon: 2 + 3 = 5\n"))


@unittest.skipUnless(HAS_TOOLS, "requiere Linux x86_64 con nasm, ld y objcopy")
class TestRealToolchain(unittest.TestCase):
    def test_pipeline_pemon_and_warao(self):
        for lang, text, tag in (("pemon", PEMON, "Pemon"), ("warao", WARAO, "Warao")):
            with tempfile.TemporaryDirectory() as td:
                res = ie.compile_and_audit(text, lang, work_dir=Path(td))
                self.assertTrue(res.success, res.diagnostics)
                self.assertEqual(res.stdout_run, f"{tag}: 2 + 3 = 5\n")
                self.assertIn("Advanced Micro Devices X86-64", res.elf_header)

    def test_text_bytes_match_handmade_encoding(self):
        """Los 55 bytes de .text producidos por nasm+ld coinciden con la codificacion manual."""
        with tempfile.TemporaryDirectory() as td:
            res = ie.compile_and_audit(PEMON, "pemon", work_dir=Path(td), run_binary=False)
            raw = Path(td, "text.bin")
            subprocess.run(["objcopy", "-O", "binary", "-j", ".text", str(res.binary_path), str(raw)], check=True)
            self.assertEqual(raw.read_bytes(), hm.encode_program(2, 3, "Pemon")[0])

    def test_audit_rejects_and_repair_loop_gives_up(self):
        bad = lambda p, g: "section .text\nglobal _start\n_start:\n    mov rax, 59\n    syscall\n"
        with tempfile.TemporaryDirectory() as td:
            res = ie.compile_and_audit(PEMON, "pemon", llm_backend=bad, work_dir=Path(td))
            self.assertFalse(res.success)
            self.assertEqual(res.attempts, 3)

    def test_repair_loop_recovers(self):
        calls = {"n": 0}

        def flaky(prompt, g):
            calls["n"] += 1
            if calls["n"] == 1:
                return "section .text\nglobal _start\n_start:\n    mov rax, al\n    mov rax, 60\n    syscall\n"
            self.assertIn("nasm", prompt)  # el error de nasm se reinyecta
            return ie.default_constrained_llm_stub(prompt, g)

        with tempfile.TemporaryDirectory() as td:
            res = ie.compile_and_audit(PEMON, "pemon", llm_backend=flaky, work_dir=Path(td))
            self.assertTrue(res.success, res.diagnostics)
            self.assertEqual(res.attempts, 2)

    def test_puturu_classifies_real_nasm_errors(self):
        cases = {
            "section .text\nglobal _start\n_start:\n    mov rax, al\n": "INVALID_OPERANDS",
            "section .text\nglobal _start\n_start:\n    lea rsi, [rel nada]\n": "UNDEFINED_SYMBOL",
            "section .text\n_start:\n    mov rax, 60\n    syscall\n": "MISSING_ENTRY_START",
            "section .text\nglobal _start\n_start:\n    mov rax 60\n": "PARSE_ERROR",
        }
        for src, cat in cases.items():
            with tempfile.TemporaryDirectory() as td:
                p = Path(td, "t.asm")
                p.write_text(src)
                err = pc.check_assembly(p)
                for lang in ("pemon", "warao"):
                    fb = pc.translate_compiler_error(err, src, lang)
                    self.assertEqual(fb.error_category, cat, err)
                    self.assertIn("pendiente de validacion", pc.format_cli_report(fb))


class TestBPE(unittest.TestCase):
    def test_fertility_ordering(self):
        rows = {r["lengua"]: r for r in bpe.measure(bpe.train_bpe(bpe.TRAIN_EN + bpe.TRAIN_ES, 80))}
        self.assertLess(rows["Ingles"]["fertilidad"], rows["Espanol"]["fertilidad"])
        self.assertLess(rows["Espanol"]["fertilidad"], rows["Warao"]["fertilidad"])
        self.assertLess(rows["Warao"]["fertilidad"], rows["Pemon"]["fertilidad"])


if __name__ == "__main__":
    unittest.main()
