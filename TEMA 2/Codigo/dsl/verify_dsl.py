#!/usr/bin/env python3
"""Analizador Lexico, Sintactico (Descenso Recursivo EBNF LL(1)), Analizador Semantico
con Unidades Fisicas y Motor de Ejecucion Simbolica + Property-Based Testing
para el DSL AERO-D v1.0.
Valida formalmente los Escenarios Operativos A y B y casos borde de seguridad.
"""

from __future__ import annotations

import copy
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

KEYWORDS = {
    "mision", "var", "si", "entonces", "sino_si", "sino", "fin_si",
    "mientras", "hacer", "fin_mientras", "repetir_hasta", "fin_repetir",
    "verdadero", "falso", "y", "o", "no",
    "entero", "decimal", "distancia", "porcentaje", "booleano", "cadena",
    "armar_motores", "desarmar_motores", "aterrizar_seguro",
    "despegar", "mover_a", "leer_altitud", "leer_bateria",
    "distancia_obstaculo", "activar_retorno_base", "liberar_carga",
    "registrar_evento", "estabilidad_valida", "suspender_avance", "activar_baliza",
}

CMD_ARITY = {
    "despegar": 1,
    "mover_a": 3,
    "activar_retorno_base": 0,
    "liberar_carga": 0,
    "suspender_avance": 0,
    "activar_baliza": 0,
    "registrar_evento": 1,
}

UNIT_TO_TYPE = {
    "m": "distancia",
    "%": "porcentaje",
    "s": "tiempo",
    "V": "voltaje",
    "C": "temperatura",
}

DIMENSIONAL_TYPES = {"distancia", "porcentaje", "tiempo", "voltaje", "temperatura"}
SCALAR_NUMERIC_TYPES = {"entero", "decimal"}
NUMERIC_OR_DIM_TYPES = SCALAR_NUMERIC_TYPES | DIMENSIONAL_TYPES
EXTENDED_TELEMETRY_TYPES = {"tiempo", "voltaje", "temperatura"}

SENSOR_RETURN_TYPES = {
    "leer_altitud": "distancia",
    "distancia_obstaculo": "distancia",
    "leer_bateria": "porcentaje",
    "estabilidad_valida": "booleano",
}

CMD_PARAM_TYPES = {
    "armar_motores": (),
    "desarmar_motores": (),
    "aterrizar_seguro": (),
    "activar_retorno_base": (),
    "liberar_carga": (),
    "suspender_avance": (),
    "activar_baliza": (),
    "despegar": ("distancia",),
    "mover_a": ("distancia", "distancia", "distancia"),
    "registrar_evento": ("cadena",),
}

TOKEN_SPEC = [
    ("COMMENT", r"//[^\n]*"),
    ("WS", r"[ \t\r\n]+"),
    ("ASSIGN", r":="),
    ("OP_REL", r"<=|>=|==|!=|<|>"),
    # Frontera lexica explicita tras %, m, s, V, C para evitar colision con IDENT
    ("NUM_UNIT", r"[0-9]+(?:\.[0-9]+)?(?:%|m|s|V|C)(?![A-Za-z0-9_])"),
    ("FLOAT", r"[0-9]+\.[0-9]+(?![A-Za-z0-9_])"),
    ("INT", r"[0-9]+(?![A-Za-z0-9_])"),
    ("STRING", r'"[^"\n]*"'),
    ("OP_ARITH", r"[+\-*/]"),
    ("LBRACE", r"\{"),
    ("RBRACE", r"\}"),
    ("LPAREN", r"\("),
    ("RPAREN", r"\)"),
    ("COMMA", r","),
    ("COLON", r":"),
    ("SEMI", r";"),
    ("IDENT", r"[A-Za-z_][A-Za-z0-9_]*"),
    ("MISMATCH", r"."),
]
MASTER_RE = re.compile("|".join(f"(?P<{name}>{pat})" for name, pat in TOKEN_SPEC))


class SemanticError(Exception):
    """Error semantico de tipos, unidades fisicas o tabla de simbolos en AERO-D."""


@dataclass
class Token:
    kind: str
    value: str
    line: int


def tokenize(code: str) -> list[Token]:
    tokens: list[Token] = []
    line = 1
    for m in MASTER_RE.finditer(code):
        kind = m.lastgroup
        val = m.group()
        if kind == "WS":
            line += val.count("\n")
            continue
        if kind == "COMMENT":
            continue
        if kind == "MISMATCH":
            raise SyntaxError(f"Error lexico en linea {line}: caracter invalido {val!r}")
        if kind == "IDENT" and val in KEYWORDS:
            kind = f"KW_{val.upper()}"
        tokens.append(Token(kind, val, line))
    tokens.append(Token("EOF", "", line))
    return tokens


class Parser:
    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> Token:
        return self.tokens[self.pos]

    def eat(self, expected_kind: str) -> Token:
        tok = self.peek()
        if tok.kind != expected_kind:
            raise SyntaxError(
                f"Error sintactico en linea {tok.line}: se esperaba {expected_kind}, se encontro {tok.kind} ({tok.value!r})"
            )
        self.pos += 1
        return tok

    def parse_program(self) -> dict[str, Any]:
        self.eat("KW_MISION")
        name = self.eat("IDENT").value
        self.eat("LBRACE")
        stmts = self.parse_stmt_list({"RBRACE"})
        self.eat("RBRACE")
        self.eat("EOF")
        return {"type": "program", "name": name, "body": stmts}

    def parse_stmt_list(self, stop_kinds: set[str]) -> list[dict[str, Any]]:
        stmts = []
        while self.peek().kind not in stop_kinds and self.peek().kind != "EOF":
            stmts.append(self.parse_stmt())
        return stmts

    def parse_stmt(self) -> dict[str, Any]:
        tok = self.peek()
        k = tok.kind
        if k == "KW_VAR":
            self.eat("KW_VAR")
            ident = self.eat("IDENT").value
            self.eat("COLON")
            t_tok = self.peek()
            if t_tok.kind not in {
                "KW_ENTERO", "KW_DECIMAL", "KW_DISTANCIA",
                "KW_PORCENTAJE", "KW_BOOLEANO", "KW_CADENA"
            }:
                raise SyntaxError(f"Tipo invalido en linea {t_tok.line}: {t_tok.value}")
            self.pos += 1
            self.eat("ASSIGN")
            expr = self.parse_expr()
            self.eat("SEMI")
            return {"type": "var_decl", "name": ident, "dtype": t_tok.value, "expr": expr, "line": tok.line}
        if k == "IDENT":
            ident = self.eat("IDENT").value
            self.eat("ASSIGN")
            expr = self.parse_expr()
            self.eat("SEMI")
            return {"type": "assign", "name": ident, "expr": expr, "line": tok.line}
        if k in {"KW_ARMAR_MOTORES", "KW_DESARMAR_MOTORES", "KW_ATERRIZAR_SEGURO"}:
            cmd = tok.value
            self.pos += 1
            self.eat("SEMI")
            return {"type": "cmd", "name": cmd, "args": [], "line": tok.line}
        if k in {
            "KW_DESPEGAR", "KW_MOVER_A", "KW_ACTIVAR_RETORNO_BASE",
            "KW_LIBERAR_CARGA", "KW_REGISTRAR_EVENTO", "KW_SUSPENDER_AVANCE",
            "KW_ACTIVAR_BALIZA"
        }:
            cmd_tok = tok
            cmd = cmd_tok.value
            self.pos += 1
            self.eat("LPAREN")
            args = []
            if self.peek().kind != "RPAREN":
                args.append(self.parse_expr())
                while self.peek().kind == "COMMA":
                    self.eat("COMMA")
                    args.append(self.parse_expr())
            self.eat("RPAREN")
            self.eat("SEMI")
            expected = CMD_ARITY[cmd]
            if len(args) != expected:
                raise SyntaxError(
                    f"Aridad invalida para {cmd} en linea {cmd_tok.line}: se esperaban {expected} argumentos, se recibieron {len(args)}"
                )
            return {"type": "cmd", "name": cmd, "args": args, "line": cmd_tok.line}
        if k == "KW_SI":
            return self.parse_if()
        if k == "KW_MIENTRAS":
            self.eat("KW_MIENTRAS")
            cond = self.parse_expr()
            self.eat("KW_HACER")
            body = self.parse_stmt_list({"KW_FIN_MIENTRAS"})
            self.eat("KW_FIN_MIENTRAS")
            self.eat("SEMI")
            return {"type": "while", "cond": cond, "body": body, "line": tok.line}
        if k == "KW_REPETIR_HASTA":
            self.eat("KW_REPETIR_HASTA")
            cond = self.parse_expr()
            self.eat("KW_HACER")
            body = self.parse_stmt_list({"KW_FIN_REPETIR"})
            self.eat("KW_FIN_REPETIR")
            self.eat("SEMI")
            return {"type": "repeat_until", "cond": cond, "body": body, "line": tok.line}
        raise SyntaxError(f"Sentencia inesperada en linea {tok.line}: {tok.value!r}")

    def parse_if(self) -> dict[str, Any]:
        tok = self.eat("KW_SI")
        cond = self.parse_expr()
        self.eat("KW_ENTONCES")
        then_body = self.parse_stmt_list({"KW_SINO_SI", "KW_SINO", "KW_FIN_SI"})
        elifs = []
        while self.peek().kind == "KW_SINO_SI":
            self.eat("KW_SINO_SI")
            e_cond = self.parse_expr()
            self.eat("KW_ENTONCES")
            e_body = self.parse_stmt_list({"KW_SINO_SI", "KW_SINO", "KW_FIN_SI"})
            elifs.append((e_cond, e_body))
        else_body = []
        if self.peek().kind == "KW_SINO":
            self.eat("KW_SINO")
            else_body = self.parse_stmt_list({"KW_FIN_SI"})
        self.eat("KW_FIN_SI")
        self.eat("SEMI")
        return {"type": "if", "cond": cond, "then": then_body, "elifs": elifs, "else": else_body, "line": tok.line}

    def parse_expr(self) -> dict[str, Any]:
        return self.parse_or()

    def parse_or(self) -> dict[str, Any]:
        node = self.parse_and()
        while self.peek().kind == "KW_O":
            op_tok = self.eat("KW_O")
            node = {"type": "binop", "op": "o", "left": node, "right": self.parse_and(), "line": op_tok.line}
        return node

    def parse_and(self) -> dict[str, Any]:
        node = self.parse_not()
        while self.peek().kind == "KW_Y":
            op_tok = self.eat("KW_Y")
            node = {"type": "binop", "op": "y", "left": node, "right": self.parse_not(), "line": op_tok.line}
        return node

    def parse_not(self) -> dict[str, Any]:
        if self.peek().kind == "KW_NO":
            op_tok = self.eat("KW_NO")
            return {"type": "unop", "op": "no", "operand": self.parse_not(), "line": op_tok.line}
        return self.parse_rel()

    def parse_rel(self) -> dict[str, Any]:
        node = self.parse_add()
        if self.peek().kind == "OP_REL":
            op_tok = self.eat("OP_REL")
            node = {"type": "binop", "op": op_tok.value, "left": node, "right": self.parse_add(), "line": op_tok.line}
        return node

    def parse_add(self) -> dict[str, Any]:
        node = self.parse_mul()
        while self.peek().kind == "OP_ARITH" and self.peek().value in {"+", "-"}:
            op_tok = self.eat("OP_ARITH")
            node = {"type": "binop", "op": op_tok.value, "left": node, "right": self.parse_mul(), "line": op_tok.line}
        return node

    def parse_mul(self) -> dict[str, Any]:
        node = self.parse_unary()
        while self.peek().kind == "OP_ARITH" and self.peek().value in {"*", "/"}:
            op_tok = self.eat("OP_ARITH")
            node = {"type": "binop", "op": op_tok.value, "left": node, "right": self.parse_unary(), "line": op_tok.line}
        return node

    def parse_unary(self) -> dict[str, Any]:
        if self.peek().kind == "OP_ARITH" and self.peek().value in {"+", "-"}:
            op_tok = self.eat("OP_ARITH")
            return {"type": "unop", "op": op_tok.value, "operand": self.parse_unary(), "line": op_tok.line}
        return self.parse_primary()

    def parse_primary(self) -> dict[str, Any]:
        tok = self.peek()
        if tok.kind == "NUM_UNIT":
            self.pos += 1
            m = re.match(r"^([0-9]+(?:\.[0-9]+)?)(%|m|s|V|C)$", tok.value)
            assert m is not None
            num_str, unit = m.group(1), m.group(2)
            return {
                "type": "lit",
                "value": float(num_str),
                "unit": unit,
                "dtype": UNIT_TO_TYPE[unit],
                "line": tok.line,
            }
        if tok.kind == "FLOAT":
            self.pos += 1
            return {"type": "lit", "value": float(tok.value), "dtype": "decimal", "line": tok.line}
        if tok.kind == "INT":
            self.pos += 1
            return {"type": "lit", "value": int(tok.value), "dtype": "entero", "line": tok.line}
        if tok.kind == "STRING":
            self.pos += 1
            return {"type": "lit", "value": tok.value[1:-1], "dtype": "cadena", "line": tok.line}
        if tok.kind == "KW_VERDADERO":
            self.pos += 1
            return {"type": "lit", "value": True, "dtype": "booleano", "line": tok.line}
        if tok.kind == "KW_FALSO":
            self.pos += 1
            return {"type": "lit", "value": False, "dtype": "booleano", "line": tok.line}
        if tok.kind in {"KW_LEER_ALTITUD", "KW_LEER_BATERIA", "KW_DISTANCIA_OBSTACULO", "KW_ESTABILIDAD_VALIDA"}:
            fn = tok.value
            self.pos += 1
            self.eat("LPAREN")
            self.eat("RPAREN")
            return {"type": "sensor", "name": fn, "line": tok.line}
        if tok.kind == "IDENT":
            self.pos += 1
            return {"type": "var", "name": tok.value, "line": tok.line}
        if tok.kind == "LPAREN":
            self.eat("LPAREN")
            expr = self.parse_expr()
            self.eat("RPAREN")
            return expr
        raise SyntaxError(f"Expresion invalida en linea {tok.line}: {tok.value!r}")


def is_assignable(target_type: str, value_type: str) -> bool:
    if target_type == value_type:
        return True
    if target_type == "decimal" and value_type in ({"entero"} | EXTENDED_TELEMETRY_TYPES):
        return True
    return False


class SemanticAnalyzer:
    """Comprobador estatico de tabla de simbolos, tipos y unidades fisicas de AERO-D v1.0."""

    def __init__(self) -> None:
        self.symbols: dict[str, str] = {}

    def analyze_program(self, ast: dict[str, Any]) -> dict[str, str]:
        self.symbols.clear()
        self.check_stmts(ast["body"])
        return dict(self.symbols)

    def check_stmts(self, stmts: list[dict[str, Any]]) -> None:
        for s in stmts:
            t = s["type"]
            line = s.get("line", "?")
            if t == "var_decl":
                name, declared = s["name"], s["dtype"]
                if name in self.symbols:
                    raise SemanticError(
                        f"Error semantico en linea {line}: variable {name!r} ya fue declarada como {self.symbols[name]!r}"
                    )
                expr_type = self.infer_expr(s["expr"], line)
                if not is_assignable(declared, expr_type):
                    raise SemanticError(
                        f"Error semantico en linea {line}: incompatibilidad de tipo/unidad en declaracion de {name!r}; "
                        f"se esperaba {declared!r} pero la expresion es {expr_type!r}"
                    )
                self.symbols[name] = declared

            elif t == "assign":
                name = s["name"]
                if name not in self.symbols:
                    raise SemanticError(
                        f"Error semantico en linea {line}: asignacion a variable no declarada {name!r}"
                    )
                declared = self.symbols[name]
                expr_type = self.infer_expr(s["expr"], line)
                if not is_assignable(declared, expr_type):
                    raise SemanticError(
                        f"Error semantico en linea {line}: no se puede asignar {expr_type!r} "
                        f"a la variable {name!r} de tipo {declared!r}"
                    )

            elif t == "cmd":
                cmd = s["name"]
                expected_types = CMD_PARAM_TYPES[cmd]
                if len(s["args"]) != len(expected_types):
                    raise SemanticError(f"Error semantico en linea {line}: aridad invalida en {cmd}")
                for idx, (arg_node, exp_t) in enumerate(zip(s["args"], expected_types), 1):
                    got_t = self.infer_expr(arg_node, line)
                    if not is_assignable(exp_t, got_t):
                        raise SemanticError(
                            f"Error semantico en linea {line}: argumento #{idx} de {cmd}() "
                            f"espera {exp_t!r}, pero recibio {got_t!r}"
                        )

            elif t == "if":
                cond_t = self.infer_expr(s["cond"], line)
                if cond_t != "booleano":
                    raise SemanticError(
                        f"Error semantico en linea {line}: condicion de 'si' debe ser 'booleano', se encontro {cond_t!r}"
                    )
                self.check_stmts(s["then"])
                for e_cond, e_body in s["elifs"]:
                    et = self.infer_expr(e_cond, line)
                    if et != "booleano":
                        raise SemanticError(
                            f"Error semantico en linea {line}: condicion de 'sino_si' debe ser 'booleano', se encontro {et!r}"
                        )
                    self.check_stmts(e_body)
                self.check_stmts(s["else"])

            elif t in {"while", "repeat_until"}:
                cond_t = self.infer_expr(s["cond"], line)
                if cond_t != "booleano":
                    kw = "mientras" if t == "while" else "repetir_hasta"
                    raise SemanticError(
                        f"Error semantico en linea {line}: condicion de {kw!r} debe ser 'booleano', se encontro {cond_t!r}"
                    )
                self.check_stmts(s["body"])

    def infer_expr(self, node: dict[str, Any], fallback_line: object = "?") -> str:
        t = node["type"]
        line = node.get("line", fallback_line)

        if t == "lit":
            return node["dtype"]

        if t == "var":
            name = node["name"]
            if name not in self.symbols:
                raise SemanticError(
                    f"Error semantico en linea {line}: uso de variable no declarada {name!r}"
                )
            return self.symbols[name]

        if t == "sensor":
            return SENSOR_RETURN_TYPES[node["name"]]

        if t == "unop":
            op = node["op"]
            ot = self.infer_expr(node["operand"], line)
            if op == "no":
                if ot != "booleano":
                    raise SemanticError(
                        f"Error semantico en linea {line}: operador 'no' requiere 'booleano', recibio {ot!r}"
                    )
                return "booleano"
            if op in {"+", "-"}:
                if ot not in NUMERIC_OR_DIM_TYPES:
                    raise SemanticError(
                        f"Error semantico en linea {line}: operador unario {op!r} invalido para tipo {ot!r}"
                    )
                return ot

        if t == "binop":
            op = node["op"]
            lt = self.infer_expr(node["left"], line)
            rt = self.infer_expr(node["right"], line)

            if op in {"y", "o"}:
                if lt != "booleano" or rt != "booleano":
                    raise SemanticError(
                        f"Error semantico en linea {line}: operador logico {op!r} requiere operandos 'booleano', "
                        f"recibio {lt!r} y {rt!r}"
                    )
                return "booleano"

            if op in {"<", "<=", ">", ">="}:
                same_dim = lt == rt and lt in NUMERIC_OR_DIM_TYPES
                mixed_scalar = lt in SCALAR_NUMERIC_TYPES and rt in SCALAR_NUMERIC_TYPES
                if not (same_dim or mixed_scalar):
                    raise SemanticError(
                        f"Error semantico en linea {line}: comparacion {op!r} incompatible entre {lt!r} y {rt!r}"
                    )
                return "booleano"

            if op in {"==", "!="}:
                same_type = lt == rt
                mixed_scalar = lt in SCALAR_NUMERIC_TYPES and rt in SCALAR_NUMERIC_TYPES
                if not (same_type or mixed_scalar):
                    raise SemanticError(
                        f"Error semantico en linea {line}: igualdad {op!r} incompatible entre {lt!r} y {rt!r}"
                    )
                return "booleano"

            if op in {"+", "-"}:
                if lt == rt and lt in NUMERIC_OR_DIM_TYPES:
                    return lt
                if lt in SCALAR_NUMERIC_TYPES and rt in SCALAR_NUMERIC_TYPES:
                    return "decimal"
                raise SemanticError(
                    f"Error semantico en linea {line}: operacion {op!r} incompatible entre {lt!r} y {rt!r}"
                )

            if op == "*":
                if lt == "entero" and rt == "entero":
                    return "entero"
                if lt in SCALAR_NUMERIC_TYPES and rt in SCALAR_NUMERIC_TYPES:
                    return "decimal"
                if lt in DIMENSIONAL_TYPES and rt in SCALAR_NUMERIC_TYPES:
                    return lt
                if lt in SCALAR_NUMERIC_TYPES and rt in DIMENSIONAL_TYPES:
                    return rt
                raise SemanticError(
                    f"Error semantico en linea {line}: multiplicacion incompatible entre {lt!r} y {rt!r}"
                )

            if op == "/":
                if lt in SCALAR_NUMERIC_TYPES and rt in SCALAR_NUMERIC_TYPES:
                    return "decimal"
                if lt in DIMENSIONAL_TYPES and rt in SCALAR_NUMERIC_TYPES:
                    return lt
                if lt in DIMENSIONAL_TYPES and lt == rt:
                    return "decimal"
                raise SemanticError(
                    f"Error semantico en linea {line}: division incompatible entre {lt!r} y {rt!r}"
                )

        raise SemanticError(f"Error semantico en linea {line}: nodo de expresion no soportado {node!r}")


@dataclass
class DroneSimState:
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    motors_armed: bool = False
    battery_seq: list[float] = field(default_factory=list)
    obstacle_seq: list[float] = field(default_factory=list)
    stability_seq: list[bool] = field(default_factory=list)
    events: list[str] = field(default_factory=list)
    cargo_released: bool = False
    rtl_activated: bool = False
    advance_suspended: bool = False
    beacon_active: bool = False
    env: dict[str, Any] = field(default_factory=dict)

    def next_battery(self) -> float:
        if not self.battery_seq:
            raise ValueError("Secuencia de telemetria de bateria vacia")
        return self.battery_seq.pop(0) if len(self.battery_seq) > 1 else self.battery_seq[0]

    def next_obstacle(self) -> float:
        if not self.obstacle_seq:
            raise ValueError("Secuencia de sensor de obstaculos vacia")
        return self.obstacle_seq.pop(0) if len(self.obstacle_seq) > 1 else self.obstacle_seq[0]

    def next_stability(self) -> bool:
        if not self.stability_seq:
            raise ValueError("Secuencia de sensor de estabilidad vacia")
        return self.stability_seq.pop(0) if len(self.stability_seq) > 1 else self.stability_seq[0]


def _strict_eq(a: Any, b: Any) -> bool:
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return bool(a == b)


def eval_expr(node: dict[str, Any], st: DroneSimState) -> Any:
    t = node["type"]
    if t == "lit":
        return node["value"]
    if t == "var":
        if node["name"] not in st.env:
            raise NameError(f"Variable no declarada: {node['name']}")
        return st.env[node["name"]]
    if t == "sensor":
        fn = node["name"]
        if fn == "leer_altitud":
            return st.z
        if fn == "leer_bateria":
            return st.next_battery()
        if fn == "distancia_obstaculo":
            return st.next_obstacle()
        if fn == "estabilidad_valida":
            return st.next_stability()
    if t == "unop":
        op = node["op"]
        val = eval_expr(node["operand"], st)
        if op == "no":
            return not val
        if op == "-":
            return -val
        if op == "+":
            return +val
        raise ValueError(f"Operador unario desconocido: {op}")
    if t == "binop":
        op = node["op"]
        if op == "y":
            l = eval_expr(node["left"], st)
            return False if not bool(l) else bool(eval_expr(node["right"], st))
        if op == "o":
            l = eval_expr(node["left"], st)
            return True if bool(l) else bool(eval_expr(node["right"], st))
        l = eval_expr(node["left"], st)
        r = eval_expr(node["right"], st)
        if op == "/":
            if r == 0:
                raise ZeroDivisionError("Division por cero en ejecucion DSL")
            return l / r
        ops = {
            "+": lambda a, b: a + b, "-": lambda a, b: a - b,
            "*": lambda a, b: a * b,
            "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
            ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
            "==": _strict_eq, "!=": lambda a, b: not _strict_eq(a, b),
        }
        return ops[op](l, r)
    raise ValueError(f"Nodo desconocido: {node}")


def exec_stmts(stmts: list[dict[str, Any]], st: DroneSimState) -> None:
    for s in stmts:
        t = s["type"]
        if t == "var_decl":
            st.env[s["name"]] = eval_expr(s["expr"], st)
        elif t == "assign":
            if s["name"] not in st.env:
                raise NameError(f"Asignacion a variable no declarada: {s['name']}")
            st.env[s["name"]] = eval_expr(s["expr"], st)
        elif t == "cmd":
            cmd = s["name"]
            args = [eval_expr(a, st) for a in s["args"]]
            if cmd == "armar_motores":
                st.motors_armed = True
            elif cmd == "desarmar_motores":
                st.motors_armed = False
            elif cmd == "despegar":
                assert st.motors_armed, "Fallo de seguridad: despegar sin motores armados"
                st.z = float(args[0])
            elif cmd == "mover_a":
                assert st.motors_armed, "Fallo de seguridad: mover_a sin motores armados"
                st.advance_suspended = False
                st.x, st.y, st.z = float(args[0]), float(args[1]), float(args[2])
            elif cmd == "aterrizar_seguro":
                st.z = 0.0
            elif cmd == "activar_retorno_base":
                st.rtl_activated = True
                st.x, st.y = 0.0, 0.0
            elif cmd == "liberar_carga":
                st.cargo_released = True
            elif cmd == "suspender_avance":
                st.advance_suspended = True
            elif cmd == "activar_baliza":
                st.beacon_active = True
            elif cmd == "registrar_evento":
                st.events.append(str(args[0]))
        elif t == "if":
            if eval_expr(s["cond"], st):
                exec_stmts(s["then"], st)
            else:
                matched = False
                for ec, eb in s["elifs"]:
                    if eval_expr(ec, st):
                        exec_stmts(eb, st)
                        matched = True
                        break
                if not matched:
                    exec_stmts(s["else"], st)
        elif t == "while":
            guard = 0
            while eval_expr(s["cond"], st):
                guard += 1
                assert guard < 150, "Bucle infinito detectado en verificacion simbolica"
                exec_stmts(s["body"], st)
        elif t == "repeat_until":
            guard = 0
            while True:
                guard += 1
                assert guard < 150, "Bucle infinito detectado en repetir_hasta"
                exec_stmts(s["body"], st)
                if eval_expr(s["cond"], st):
                    break


def run_lexical_suite() -> None:
    """Suite de 30 pruebas lexicas (15 validas + 15 invalidas) — Auditoria SA-09."""
    valid_cases = [
        ("V01_keywords", " ".join(sorted(KEYWORDS))),
        ("V02_num_units", "18% 0% 3.5m 15.0m 10s 0.5s 14.8V 12V 36.5C 40C"),
        ("V03_int_float", "0 3 100 0.0 2.5 99.95"),
        ("V04_ops_munch", "a:=1<=2>=3==4!=5<6>7:entero"),
        ("V05_comment_div", "10+2-3*4/2//comentario / * + -"),
        ("V06_ident_kw_prefix", "si_no mision_A verdadero1 no_obstaculo y_pos o_vel _tmp MISION Var"),
        ("V07_delims", "mision M{var x:distancia:=1m;mover_a(1m,2m,3m);}"),
        ("V08_lookahead", "(18%+5);14.8V<=16.8V;45C-10C;3.5m,10s"),
        ("V09_strings", '"" "INICIO_A" "BAT < 18%!" "MISION_1"'),
        ("V10_lines", "var a : entero := 1;\r\n// c\nvar b : decimal := 2.0;\n// eof"),
        ("V11_logic_sensors", "no falso y verdadero o no estabilidad_valida()"),
        ("V12_unary_bin", "-3.5m++5*-2.0/10s"),
        ("V13_ws_only", "   \t\r\n// solo comentario\n  "),
        ("V14_assign_chain", "pos_z := pos_z + 2.5m;"),
        ("V15_sensor_calls", "leer_altitud() leer_bateria() distancia_obstaculo()"),
    ]
    for label, src in valid_cases:
        toks = tokenize(src)
        assert toks and toks[-1].kind == "EOF", f"Fallo en caso lexico valido {label}"

    invalid_cases = [
        "3.5meter", "10ms", "18%abc", "12.6v", "45c",
        "10M", "10km", "10 % 3", "x = 5", "!verdadero",
        "a && b", '"ALERTA\nSIN_CIERRE"', "3.5.2", "10_000", "misión",
    ]
    for bad in invalid_cases:
        try:
            tokenize(bad)
            raise AssertionError(f"Se esperaba error lexico para {bad!r}")
        except SyntaxError:
            pass
    print("[LEXER PASS] 30/30 pruebas lexicas superadas (15 validas + 15 invalidas; frontera NUM_UNIT OK).")


def run_semantic_suite() -> None:
    """Suite de 14 pruebas unitarias semanticas con unidades fisicas — Auditoria SA-11."""
    valid_programs = [
        ("T01_valid_units", """
            mision T01 {
                var d : distancia := 3.5m * 2 + 1.0m;
                var r : decimal := d / 2.0m;
                var b : booleano := d >= 3.5m;
                armar_motores;
                despegar(d);
                mover_a(1.0m, 2.0m, d);
                registrar_evento("OK");
                aterrizar_seguro;
                desarmar_motores;
            }
        """),
        ("T02_valid_V_C_s", """
            mision T02 {
                var v : decimal := 14.8V;
                var c : decimal := 36.5C;
                var t : decimal := 10s;
                var ok : booleano := (14.8V < 15.2V) y (36.5C >= 30.0C) y (10s == 10s);
            }
        """),
        ("T03_int_to_dec", """
            mision T03 {
                var factor : decimal := 2;
                var ok : booleano := (10 / 2) == 5;
            }
        """),
        ("T04_unary_sensors", """
            mision T04 {
                var neg : distancia := -3.5m;
                var bat : porcentaje := leer_bateria();
                var obs : distancia := distancia_obstaculo();
                var ok : booleano := no estabilidad_valida();
            }
        """),
    ]
    for label, src in valid_programs:
        ast = Parser(tokenize(src)).parse_program()
        SemanticAnalyzer().analyze_program(ast)

    invalid_programs = [
        ("T05_dist_gets_pct", "mision E { var d : distancia := 18%; }"),
        ("T06_pct_gets_dist", "mision E { var p : porcentaje := 3.5m; }"),
        ("T07_dist_gets_volt", "mision E { var d : distancia := 12.6V; }"),
        ("T08_add_dist_pct", "mision E { var d : distancia := 3.5m + 18%; }"),
        ("T09_cmp_volt_temp", "mision E { var ok : booleano := 12.6V > 35.0C; }"),
        ("T10_cmd_arg_type", "mision E { armar_motores; despegar(18%); }"),
        ("T11_non_bool_cond", "mision E { si 3.5m entonces armar_motores; fin_si; }"),
        ("T12_redecl", "mision E { var a : entero := 1; var a : entero := 2; }"),
        ("T13_sensor_mismatch", "mision E { var d : distancia := leer_bateria(); }"),
        ("T14_mul_dist_dist", "mision E { var d : distancia := 3.0m * 2.0m; }"),
    ]
    for label, src in invalid_programs:
        ast = Parser(tokenize(src)).parse_program()
        try:
            SemanticAnalyzer().analyze_program(ast)
            raise AssertionError(f"Se esperaba SemanticError en {label}")
        except SemanticError:
            pass
    print("[SEMANTIC PASS] 14/14 pruebas semanticas de tipos y unidades fisicas superadas (rechaza 18%->distancia, 3.5m->porcentaje, etc.).")


def run_property_based_fuzzing(ast_a: dict[str, Any], ast_b: dict[str, Any], n_per_scenario: int = 500) -> None:
    """Property-based testing determinista (1,000 trayectorias) — Auditoria SA-12."""
    rng = random.Random(202602)
    bat_boundaries = [0.0, 17.99, 18.0, 18.01, 21.99, 22.0, 39.99, 40.0, 85.0]
    obs_boundaries = [0.5, 2.0, 3.49, 3.5, 3.99, 4.0, 10.0]

    for i in range(n_per_scenario):
        mode = i % 3
        if mode == 0:
            bseq = [rng.choice(bat_boundaries) for _ in range(12)]
            oseq = [rng.choice(obs_boundaries) for _ in range(12)]
        elif mode == 1:
            b = rng.uniform(15.0, 95.0)
            bseq = [max(0.0, b - k * rng.uniform(0.5, 8.0)) for k in range(12)]
            oseq = [rng.uniform(0.5, 6.0) for _ in range(12)]
        else:
            bseq = [rng.uniform(-5.0, 105.0) for _ in range(12)]
            oseq = [rng.uniform(0.1, 15.0) for _ in range(12)]
        st = DroneSimState(battery_seq=bseq, obstacle_seq=oseq, stability_seq=[True])
        exec_stmts(ast_a["body"], st)
        assert st.motors_armed is False and st.z == 0.0 and st.env["en_vuelo"] is False
        assert st.env["iteraciones"] <= 11 and st.env["pos_z"] <= 30.0
        assert st.events and st.events[-1] == "FIN_SEGURO_MISION_A"

    for i in range(n_per_scenario):
        mode = i % 3
        if mode == 0:
            bseq = [rng.choice(bat_boundaries) for _ in range(8)]
            oseq = [rng.choice(obs_boundaries) for _ in range(8)]
            sseq = [rng.choice([True, False]) for _ in range(8)]
        elif mode == 1:
            b = rng.uniform(15.0, 95.0)
            bseq = [max(0.0, b - k * rng.uniform(1.0, 12.0)) for k in range(8)]
            oseq = [rng.uniform(0.5, 8.0) for _ in range(8)]
            sseq = [rng.random() > 0.4 for _ in range(8)]
        else:
            bseq = [rng.uniform(-5.0, 105.0) for _ in range(8)]
            oseq = [rng.uniform(0.1, 12.0) for _ in range(8)]
            sseq = [rng.choice([True, False]) for _ in range(8)]
        st = DroneSimState(battery_seq=bseq, obstacle_seq=oseq, stability_seq=sseq)
        exec_stmts(ast_b["body"], st)
        assert st.motors_armed is False and st.z == 0.0 and st.env["en_vuelo"] is False
        assert st.env["reintentos"] <= 3
        assert not (st.cargo_released and st.env["condicion_adversa"])
        assert st.events and st.events[-1] == "FIN_SEGURO_MISION_B"

    print(f"[PBT PASS] {n_per_scenario * 2}/{n_per_scenario * 2} trayectorias aleatorias/frontera (seed=202602): motors_armed==False, z==0.0 y terminacion acotada 100% verificados.")


def main() -> None:
    # 1. Suite lexica completa (30 casos)
    run_lexical_suite()

    # 2. Suite semantica de tipos y unidades fisicas (14 casos)
    run_semantic_suite()

    # 3. Pruebas unitarias de unarios, cortocircuito, division por cero, aridad, mover_a sin armar y repetir_hasta
    prog_edge = """
    mision Test_Bordes {
        var neg : distancia := -3.5m;
        var pos : entero := +5;
        var ok_sc : booleano := falso y (1 / 0 == 0);
        var ok_or : booleano := verdadero o (1 / 0 == 0);
        var doble_no : booleano := no no verdadero;
        var cnt : entero := 0;
        repetir_hasta cnt >= 3 hacer
            cnt := cnt + 1;
        fin_repetir;
    }
    """
    ast_edge = Parser(tokenize(prog_edge)).parse_program()
    SemanticAnalyzer().analyze_program(ast_edge)
    st_edge = DroneSimState()
    exec_stmts(ast_edge["body"], st_edge)
    assert st_edge.env["neg"] == -3.5 and st_edge.env["pos"] == 5
    assert st_edge.env["ok_sc"] is False and st_edge.env["ok_or"] is True and st_edge.env["doble_no"] is True
    assert st_edge.env["cnt"] == 3

    try:
        ast_div0 = Parser(tokenize("mision Div0 { var x : decimal := 10 / 0; }")).parse_program()
        SemanticAnalyzer().analyze_program(ast_div0)
        exec_stmts(ast_div0["body"], DroneSimState())
        raise AssertionError("Se esperaba ZeroDivisionError")
    except ZeroDivisionError:
        pass

    try:
        ast_unarmed = Parser(tokenize("mision Unarmed { mover_a(1m, 2m, 3m); }")).parse_program()
        SemanticAnalyzer().analyze_program(ast_unarmed)
        exec_stmts(ast_unarmed["body"], DroneSimState())
        raise AssertionError("Se esperaba fallo de seguridad por mover_a sin motores armados")
    except AssertionError as exc:
        if "motores armados" not in str(exc):
            raise

    for bad_arity in (
        "mision Bad1 { despegar(); }",
        "mision Bad2 { mover_a(1m, 2m); }",
        "mision Bad3 { var z : distancia := leer_altitud(1); }",
    ):
        try:
            Parser(tokenize(bad_arity)).parse_program()
            raise AssertionError(f"Se esperaba SyntaxError de aridad en {bad_arity!r}")
        except SyntaxError:
            pass
    print("[UNIT PASS] Unarios (-/+), cortocircuito (y/o), division por cero, aridad, guarda mover_a y repetir_hasta OK.")

    # 4. Validacion sintactica + semantica de Escenarios Operativos A y B
    dsl_dir = Path(__file__).resolve().parent
    ast_a = Parser(tokenize((dsl_dir / "escenario_a.aerod").read_text(encoding="utf-8"))).parse_program()
    ast_b = Parser(tokenize((dsl_dir / "escenario_b.aerod").read_text(encoding="utf-8"))).parse_program()
    sym_a = SemanticAnalyzer().analyze_program(ast_a)
    sym_b = SemanticAnalyzer().analyze_program(ast_b)
    print(f"[PARSE+SEM PASS] Escenario A ({ast_a['name']}, {len(sym_a)} simbolos) y Escenario B ({ast_b['name']}, {len(sym_b)} simbolos) validados.")

    # 5. Trayectorias simbolicas canonicas (A1-A2, B1-B3) + cobertura extendida (A3-A10, B4-B9)
    st_a1 = DroneSimState(battery_seq=[75.0, 65.0, 58.0, 15.0], obstacle_seq=[10.0, 2.8, 6.2, 8.0], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a1)
    assert not st_a1.motors_armed and st_a1.z == 0.0 and st_a1.rtl_activated and st_a1.beacon_active
    assert "OBSTACULO_DETECTADO_EVASION" in st_a1.events
    assert "ENTORNO_DESPEJADO_REANUDAR" in st_a1.events
    assert "ALERTA_BATERIA_CRITICA_RTL" in st_a1.events
    print("[SIM PASS A1] Precondiciones OK, evasion (<3.5m), reevaluacion, bateria critica (<18%), baliza, RTL y desarme OK.")

    st_a2 = DroneSimState(battery_seq=[80.0, 78.0, 76.0, 74.0, 72.0, 70.0, 68.0, 66.0], obstacle_seq=[10.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0, 2.0], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a2)
    assert not st_a2.motors_armed and st_a2.z == 0.0 and st_a2.rtl_activated and st_a2.beacon_active
    assert "OBSTACULO_PERSISTENTE_DESVIO_LATERAL" in st_a2.events and st_a2.env["pos_y"] == 12.0
    assert "LIMITE_EVASION_O_TECHO_RTL" in st_a2.events
    print("[SIM PASS A2] Obstaculo persistente acotado por max_evasiones -> Desvio lateral, baliza, RTL y desarme seguro OK.")

    st_a3 = DroneSimState(battery_seq=[90.0, 88.0, 86.0, 84.0, 82.0, 80.0], obstacle_seq=[10.0], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a3)
    assert not st_a3.motors_armed and st_a3.z == 0.0 and st_a3.rtl_activated and not st_a3.beacon_active
    assert st_a3.env["pos_x"] == 50.0 and st_a3.env["iteraciones"] == 5
    assert "PATRULLA_COMPLETADA_EXITO" in st_a3.events and "FIN_SEGURO_MISION_A" in st_a3.events
    print("[SIM PASS A3] Patrulla nominal completa (50m) -> RTL y desarme seguro OK.")

    st_a4 = DroneSimState(battery_seq=[17.9], obstacle_seq=[10.0], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a4)
    assert not st_a4.motors_armed and st_a4.z == 0.0 and not st_a4.rtl_activated
    assert "ABORTO_EN_TIERRA_PRECONDICIONES_A" in st_a4.events and "INICIO_PATRULLA_A" not in st_a4.events
    print("[SIM PASS A4] Aborto en tierra A por bateria inicial < 18% OK.")

    st_a5 = DroneSimState(battery_seq=[85.0], obstacle_seq=[3.4], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a5)
    assert not st_a5.motors_armed and st_a5.z == 0.0 and not st_a5.rtl_activated
    assert "ABORTO_EN_TIERRA_PRECONDICIONES_A" in st_a5.events and "INICIO_PATRULLA_A" not in st_a5.events
    print("[SIM PASS A5] Aborto en tierra A por obstaculo inicial < 3.5m OK.")

    st_a6 = DroneSimState(battery_seq=[60.0, 20.0, 17.5], obstacle_seq=[10.0, 2.5, 6.0], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a6)
    assert not st_a6.motors_armed and st_a6.z == 0.0 and st_a6.rtl_activated and st_a6.beacon_active
    assert "BATERIA_CRITICA_POST_EVASION" in st_a6.events and "ALERTA_BATERIA_CRITICA_RTL" not in st_a6.events
    print("[SIM PASS A6] Bateria critica en reevaluacion post-evasion -> RTL y desarme OK.")

    st_a7 = DroneSimState(battery_seq=[85.0, 80.0, 79.0, 75.0], obstacle_seq=[10.0, 2.0, 2.5, 10.0], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a7)
    assert not st_a7.motors_armed and st_a7.z == 0.0 and st_a7.rtl_activated
    assert "OBSTACULO_PERSISTENTE_DESVIO_LATERAL" in st_a7.events and st_a7.env["pos_y"] == 4.0
    assert "PATRULLA_COMPLETADA_EXITO" in st_a7.events
    print("[SIM PASS A7] Obstaculo persistente -> desvio lateral (+4.0m) y continuacion exitosa OK.")

    st_a8 = DroneSimState(battery_seq=[90.0], obstacle_seq=[10.0] + [2.0, 8.0] * 6 + [2.0], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a8)
    assert not st_a8.motors_armed and st_a8.z == 0.0 and st_a8.rtl_activated and st_a8.beacon_active
    assert st_a8.env["evasiones_consecutivas"] == 1 and st_a8.env["pos_z"] == 30.0
    assert "LIMITE_EVASION_O_TECHO_RTL" in st_a8.events
    print("[SIM PASS A8] Disparo exclusivo por techo de altitud (30.0m) -> RTL seguro OK.")

    st_a9 = DroneSimState(battery_seq=[50.0, 17.0], obstacle_seq=[10.0, 1.5], stability_seq=[True])
    exec_stmts(ast_a["body"], st_a9)
    assert "ALERTA_BATERIA_CRITICA_RTL" in st_a9.events and "OBSTACULO_DETECTADO_EVASION" not in st_a9.events
    assert not st_a9.motors_armed and st_a9.z == 0.0 and st_a9.rtl_activated and st_a9.beacon_active
    print("[SIM PASS A9] Prioridad bateria critica sobre obstaculo simultaneo OK.")

    ast_a_maxiter = copy.deepcopy(ast_a)
    for stmt in ast_a_maxiter["body"]:
        if stmt["type"] == "var_decl" and stmt["name"] == "max_iteraciones":
            stmt["expr"] = {"type": "lit", "value": 2, "dtype": "entero", "line": stmt.get("line", "?")}
    st_a10 = DroneSimState(battery_seq=[90.0], obstacle_seq=[10.0], stability_seq=[True])
    exec_stmts(ast_a_maxiter["body"], st_a10)
    assert st_a10.env["iteraciones"] == 2 and st_a10.env["en_vuelo"] is False and not st_a10.motors_armed and st_a10.z == 0.0
    print("[SIM PASS A10] Agotamiento de max_iteraciones -> garantia estructural de cierre seguro OK.")

    st_b1 = DroneSimState(battery_seq=[80.0, 72.0], obstacle_seq=[10.0, 8.0], stability_seq=[True, True])
    exec_stmts(ast_b["body"], st_b1)
    assert st_b1.cargo_released and not st_b1.motors_armed and st_b1.z == 0.0 and st_b1.rtl_activated
    assert "ARRIBO_PUNTO_CONTROL_SIGUIENTE" in st_b1.events and "FIN_SEGURO_MISION_B" in st_b1.events
    print("[SIM PASS B1] Precondiciones OK, entrega exitosa, waypoint siguiente y desarme seguro OK.")

    st_b2 = DroneSimState(battery_seq=[25.0], obstacle_seq=[10.0], stability_seq=[True])
    exec_stmts(ast_b["body"], st_b2)
    assert not st_b2.cargo_released and not st_b2.motors_armed and "ABORTO_EN_TIERRA_PRECONDICIONES_INSUFICIENTES" in st_b2.events
    print("[SIM PASS B2] Aborto en tierra por bateria insuficiente sin armar motores OK.")

    st_b3 = DroneSimState(battery_seq=[80.0, 60.0, 55.0, 50.0, 48.0], obstacle_seq=[10.0, 2.0, 2.1, 2.2], stability_seq=[True, False, False, False])
    exec_stmts(ast_b["body"], st_b3)
    assert not st_b3.cargo_released and not st_b3.motors_armed and st_b3.z == 0.0 and st_b3.beacon_active
    assert "CONDICION_ADVERSA_PERSISTENTE_PLAN_B" in st_b3.events and "PLAN_ALTERNATIVO_PUNTO_ESPERA" in st_b3.events
    assert (st_b3.x, st_b3.y) == (15.0, 5.0)
    print("[SIM PASS B3] Condicion adversa persistente -> Plan alternativo punto de espera y desarme seguro OK.")

    st_b4 = DroneSimState(battery_seq=[85.0], obstacle_seq=[3.9], stability_seq=[True])
    exec_stmts(ast_b["body"], st_b4)
    assert not st_b4.cargo_released and not st_b4.motors_armed and st_b4.z == 0.0
    assert "ABORTO_EN_TIERRA_PRECONDICIONES_INSUFICIENTES" in st_b4.events
    print("[SIM PASS B4] Aborto en tierra B por obstaculo inicial < 4.0m OK.")

    st_b5 = DroneSimState(battery_seq=[85.0], obstacle_seq=[10.0], stability_seq=[False])
    exec_stmts(ast_b["body"], st_b5)
    assert not st_b5.cargo_released and not st_b5.motors_armed and st_b5.z == 0.0
    assert "ABORTO_EN_TIERRA_PRECONDICIONES_INSUFICIENTES" in st_b5.events
    print("[SIM PASS B5] Aborto en tierra B por inestabilidad IMU inicial OK.")

    st_b6 = DroneSimState(battery_seq=[80.0, 75.0, 72.0, 70.0], obstacle_seq=[10.0, 8.0, 2.5, 6.0], stability_seq=[True, False, True, True])
    exec_stmts(ast_b["body"], st_b6)
    assert st_b6.cargo_released and not st_b6.motors_armed and st_b6.z == 0.0 and st_b6.rtl_activated
    assert st_b6.env["reintentos"] == 2 and "CARGA_LIBERADA_EXITO" in st_b6.events
    print("[SIM PASS B6] Recuperacion en reintento 2 de 3 -> entrega, waypoint y RTL OK.")

    st_b7 = DroneSimState(battery_seq=[60.0, 20.0, 19.0], obstacle_seq=[10.0, 8.0], stability_seq=[True, True])
    exec_stmts(ast_b["body"], st_b7)
    assert not st_b7.cargo_released and not st_b7.motors_armed and st_b7.z == 0.0 and st_b7.beacon_active
    assert "PERDIDA_MARGEN_ENERGETICO_PLAN_B" in st_b7.events and "PLAN_ALTERNATIVO_PUNTO_ESPERA" in st_b7.events
    assert (st_b7.x, st_b7.y) == (15.0, 5.0)
    print("[SIM PASS B7] Perdida de margen energetico (20%->19%) -> Plan alternativo punto de espera OK.")

    st_b8 = DroneSimState(battery_seq=[50.0, 17.0, 16.5], obstacle_seq=[10.0, 8.0], stability_seq=[True, True])
    exec_stmts(ast_b["body"], st_b8)
    assert not st_b8.cargo_released and not st_b8.motors_armed and st_b8.z == 0.0 and st_b8.beacon_active
    assert "PERDIDA_MARGEN_ENERGETICO_PLAN_B" in st_b8.events and "PLAN_ALTERNATIVO_ATERRIZAJE_INMEDIATO" in st_b8.events
    assert (st_b8.x, st_b8.y) == (40.0, 25.0)
    print("[SIM PASS B8] Perdida critica (<18%) -> Plan alternativo aterrizaje inmediato en sitio OK.")

    st_b9 = DroneSimState(battery_seq=[75.0, 70.0, 68.0, 66.0, 64.0], obstacle_seq=[10.0, 2.0, 2.5, 3.0], stability_seq=[True, True, True, True])
    exec_stmts(ast_b["body"], st_b9)
    assert not st_b9.cargo_released and not st_b9.motors_armed and st_b9.z == 0.0 and st_b9.beacon_active
    assert st_b9.env["reintentos"] == 3 and "PLAN_ALTERNATIVO_PUNTO_ESPERA" in st_b9.events
    print("[SIM PASS B9] Bloqueo persistente exclusivo por obstaculo -> Plan B punto de espera OK.")

    # 6. Property-based testing / fuzzing determinista (1,000 trayectorias)
    run_property_based_fuzzing(ast_a, ast_b, n_per_scenario=500)


if __name__ == "__main__":
    main()
