"""
Fase 4 (Parte A): Generador de Código Intermedio (Tres Direcciones / Cuádruplos).
Recorre el AST validado y decorado con tipos por semantico.py y produce:
- Lista de cuádruplos (op, arg1, arg2, result)
- Metadatos de tipos por función y variables globales para mips.py (Parte B)
- Soporte opcional para plegado de constantes (--opt)
"""

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
from sintactico import ASTNode


@dataclass
class Quad:
    """Representa una instrucción de código intermedio en formato cuádruplo."""
    op: str
    arg1: str = ""
    arg2: str = ""
    result: str = ""

    def format_tac(self) -> str:
        """Devuelve la representación legible en Código de Tres Direcciones."""
        op, a1, a2, res = self.op, self.arg1, self.arg2, self.result
        if op == "=":
            return f"{res} = {a1}"
        if op in ("+", "-", "*", "/", "<", ">", "<=", ">=", "==", "!="):
            return f"{res} = {a1} {op} {a2}"
        if op == "neg":
            return f"{res} = -{a1}"
        if op == "itof":
            return f"{res} = (float) {a1}"
        if op == "label":
            return f"{res}:"
        if op == "goto":
            return f"goto {res}"
        if op == "if_false":
            return f"if_false {a1} goto {res}"
        if op == "param":
            return f"param {a1}"
        if op == "call":
            if res:
                return f"{res} = call {a1}, {a2}"
            return f"call {a1}, {a2}"
        if op == "return":
            return f"return {a1}" if a1 else "return"
        if op == "func":
            return f"func {a1}({a2}):"
        if op == "end_func":
            return "end_func"
        if op == "halt":
            return "halt"
        return f"{op} {a1} {a2} {res}".strip()


class IntermediateCodeGenerator:
    """
    Generador de Código Intermedio (Cuádruplos).
    Maneja ámbitos con renombramiento por shadowing (x -> x.1, x.2),
    conversiones implícitas int -> float (itof), llamadas anidadas y
    registro de tipos para el generador de ensamblador MIPS.
    """

    def __init__(self, fold_constants: bool = False) -> None:
        self.fold_constants: bool = fold_constants
        self.quads: List[Quad] = []
        self._temp_counter: int = 0
        self._label_counter: int = 0

        # Renombramiento por ámbitos (pila de mapas nombre_fuente -> nombre_interno)
        self._scope_stack: List[Dict[str, str]] = [{}]
        self._name_counts: Dict[str, int] = {}

        # Registro de tipos para la Parte B (MIPS)
        self.global_vars: Dict[str, str] = {}
        self.func_return_types: Dict[str, str] = {}
        self.func_param_types: Dict[str, List[str]] = {}
        self.func_param_names: Dict[str, List[str]] = {}
        self.func_var_types: Dict[str, Dict[str, str]] = {"__global__": {}}

        self._current_func: str = "__global__"

    # ------------------------------------------------------------------
    # Utilidades de emisión, temporales, etiquetas y tipos
    # ------------------------------------------------------------------

    def emit(self, op: str, arg1: str = "", arg2: str = "", result: str = "") -> Quad:
        q = Quad(op, arg1, arg2, result)
        self.quads.append(q)
        return q

    def new_temp(self, var_type: str) -> str:
        self._temp_counter += 1
        t = f"t{self._temp_counter}"
        self.func_var_types.setdefault(self._current_func, {})[t] = var_type
        return t

    def new_label(self) -> str:
        self._label_counter += 1
        return f"L{self._label_counter}"

    def _enter_scope(self) -> None:
        self._scope_stack.append({})

    def _exit_scope(self) -> None:
        self._scope_stack.pop()

    def _declare_name(self, raw_name: str, var_type: str, is_global: bool = False) -> str:
        """
        Asigna un nombre único en el código intermedio.
        Si el nombre ya se usó antes (shadowing), genera nombre.1, nombre.2, ...
        """
        count = self._name_counts.get(raw_name, 0)
        if count == 0:
            unique = raw_name
        else:
            unique = f"{raw_name}.{count}"
        self._name_counts[raw_name] = count + 1
        self._scope_stack[-1][raw_name] = unique

        if is_global:
            self.global_vars[unique] = var_type
        else:
            self.func_var_types.setdefault(self._current_func, {})[unique] = var_type
        return unique

    def _resolve_name(self, raw_name: str) -> str:
        for scope in reversed(self._scope_stack):
            if raw_name in scope:
                return scope[raw_name]
        return raw_name

    def _lookup_var_type(self, unique_name: str) -> str:
        fn_map = self.func_var_types.get(self._current_func, {})
        if unique_name in fn_map:
            return fn_map[unique_name]
        if unique_name in self.global_vars:
            return self.global_vars[unique_name]
        return "int"

    def convert(self, place: str, from_type: str, to_type: str) -> Tuple[str, str]:
        """Inserta 'itof' si se requiere promoción implícita int -> float."""
        if from_type == "int" and to_type == "float":
            if self.fold_constants and self._is_int_literal(place):
                return f"{int(place)}.0", "float"
            t = self.new_temp("float")
            self.emit("itof", place, "", t)
            return t, "float"
        return place, from_type

    @staticmethod
    def _default_value(var_type: str) -> str:
        if var_type == "float":
            return "0.0"
        if var_type == "string":
            return '""'
        return "0"

    @staticmethod
    def _is_int_literal(val: str) -> bool:
        if not val:
            return False
        if val[0] == "-":
            return len(val) > 1 and val[1:].isdigit()
        return val.isdigit()

    @staticmethod
    def _is_float_literal(val: str) -> bool:
        if not val or val.startswith('"'):
            return False
        if "." not in val:
            return False
        try:
            float(val)
            return True
        except ValueError:
            return False

    # ------------------------------------------------------------------
    # Punto de entrada principal
    # ------------------------------------------------------------------

    def generate(self, ast: ASTNode) -> List[Quad]:
        """Traduce el AST completo siguiendo la estructura global -> main -> halt -> funciones."""
        functions: List[ASTNode] = []
        globals_nodes: List[ASTNode] = []

        # Primera pasada: registrar firmas de todas las funciones
        for child in ast.children:
            if child.kind == "Funcion":
                parts = (child.value or "").split()
                ret_type = child.data_type or parts[0]
                fname = parts[1] if len(parts) > 1 else parts[0]
                p_types: List[str] = []
                for sub in child.children:
                    if sub.kind == "Parametros":
                        for p in sub.children:
                            p_parts = (p.value or "").split()
                            p_types.append(p.data_type or p_parts[0])
                self.func_return_types[fname] = ret_type
                self.func_param_types[fname] = p_types
                functions.append(child)
            else:
                globals_nodes.append(child)

        # 1. Código global
        self._current_func = "__global__"
        for node in globals_nodes:
            self._gen_stmt(node, is_global=True)

        # 2. Llamada a main (si existe) y halt
        if "main" in self.func_return_types:
            self.emit("call", "main", "0", "")
        self.emit("halt")

        # 3. Código de cada función en el orden de declaración
        for fn in functions:
            self._gen_function(fn)

        return self.quads

    # ------------------------------------------------------------------
    # Generación de funciones y sentencias
    # ------------------------------------------------------------------

    def _gen_function(self, node: ASTNode) -> None:
        parts = (node.value or "").split()
        fname = parts[1] if len(parts) > 1 else parts[0]

        self._current_func = fname
        self.func_var_types[fname] = {}
        self._enter_scope()

        params_node: Optional[ASTNode] = None
        body_node: Optional[ASTNode] = None
        for child in node.children:
            if child.kind == "Parametros":
                params_node = child
            elif child.kind == "Bloque":
                body_node = child

        param_unique_names: List[str] = []
        if params_node is not None:
            for p in params_node.children:
                p_parts = (p.value or "").split()
                p_type = p.data_type or p_parts[0]
                p_raw = p_parts[1] if len(p_parts) > 1 else p_parts[0]
                u_name = self._declare_name(p_raw, p_type, is_global=False)
                param_unique_names.append(u_name)

        self.func_param_names[fname] = param_unique_names
        params_str = ", ".join(param_unique_names)
        self.emit("func", fname, params_str, "")

        if body_node is not None:
            for stmt in body_node.children:
                self._gen_stmt(stmt, is_global=False)

        self.emit("end_func")
        self._exit_scope()
        self._current_func = "__global__"

    def _gen_stmt(self, node: ASTNode, is_global: bool = False) -> None:
        kind = node.kind

        if kind == "Declaracion":
            decl_type = node.data_type or node.value or "int"
            for var_node in node.children:
                raw_name = var_node.value or ""
                if var_node.children:
                    val_place, val_type = self._gen_expr(var_node.children[0])
                    val_place, _ = self.convert(val_place, val_type, decl_type)
                    u_name = self._declare_name(raw_name, decl_type, is_global=is_global)
                    self.emit("=", val_place, "", u_name)
                else:
                    u_name = self._declare_name(raw_name, decl_type, is_global=is_global)
                    self.emit("=", self._default_value(decl_type), "", u_name)

        elif kind == "Bloque":
            self._enter_scope()
            for stmt in node.children:
                self._gen_stmt(stmt, is_global=False)
            self._exit_scope()

        elif kind == "SentenciaExpresion":
            if node.children:
                self._gen_expr(node.children[0], discard_result=True)

        elif kind == "SentenciaVacia":
            return

        elif kind == "If":
            cond_place, _ = self._gen_expr(node.children[0])
            has_else = len(node.children) > 2 and node.children[2].kind == "Else"
            if not has_else:
                l_end = self.new_label()
                self.emit("if_false", cond_place, "", l_end)
                if len(node.children) > 1:
                    self._gen_stmt(node.children[1])
                self.emit("label", "", "", l_end)
            else:
                l_else = self.new_label()
                l_end = self.new_label()
                self.emit("if_false", cond_place, "", l_else)
                self._gen_stmt(node.children[1])
                self.emit("goto", "", "", l_end)
                self.emit("label", "", "", l_else)
                for sub in node.children[2].children:
                    self._gen_stmt(sub)
                self.emit("label", "", "", l_end)

        elif kind == "While":
            l_start = self.new_label()
            l_end = self.new_label()
            self.emit("label", "", "", l_start)
            cond_place, _ = self._gen_expr(node.children[0])
            self.emit("if_false", cond_place, "", l_end)
            if len(node.children) > 1:
                self._gen_stmt(node.children[1])
            self.emit("goto", "", "", l_start)
            self.emit("label", "", "", l_end)

        elif kind == "For":
            self._enter_scope()
            init_node, cond_node, step_node = node.children[0], node.children[1], node.children[2]
            body_node = node.children[3] if len(node.children) > 3 else None

            if init_node.children:
                init_child = init_node.children[0]
                if init_child.kind == "Declaracion":
                    self._gen_stmt(init_child)
                else:
                    self._gen_expr(init_child, discard_result=True)

            l_start = self.new_label()
            l_end = self.new_label()
            self.emit("label", "", "", l_start)

            if cond_node.children:
                cond_place, _ = self._gen_expr(cond_node.children[0])
                self.emit("if_false", cond_place, "", l_end)

            if body_node is not None:
                self._gen_stmt(body_node)

            if step_node.children:
                self._gen_expr(step_node.children[0], discard_result=True)

            self.emit("goto", "", "", l_start)
            self.emit("label", "", "", l_end)
            self._exit_scope()

        elif kind == "Return":
            ret_type = self.func_return_types.get(self._current_func, "void")
            if node.children:
                val_place, val_type = self._gen_expr(node.children[0])
                val_place, _ = self.convert(val_place, val_type, ret_type)
                self.emit("return", val_place, "", "")
            else:
                self.emit("return")

    # ------------------------------------------------------------------
    # Generación de expresiones
    # ------------------------------------------------------------------

    def _try_fold_binary(
        self, op: str, left: str, right: str, result_type: str
    ) -> Optional[str]:
        """Plegado de constantes opcional (--opt) para expresiones literales."""
        if not self.fold_constants:
            return None
        if result_type == "int" and self._is_int_literal(left) and self._is_int_literal(right):
            a, b = int(left), int(right)
            if op == "+":
                return str(a + b)
            if op == "-":
                return str(a - b)
            if op == "*":
                return str(a * b)
            if op == "/" and b != 0:
                return str(int(a / b))  # truncado hacia cero como MIPS
            if op == "<":
                return "1" if a < b else "0"
            if op == ">":
                return "1" if a > b else "0"
            if op == "<=":
                return "1" if a <= b else "0"
            if op == ">=":
                return "1" if a >= b else "0"
            if op == "==":
                return "1" if a == b else "0"
            if op == "!=":
                return "1" if a != b else "0"
        return None

    def _gen_expr(self, node: ASTNode, discard_result: bool = False) -> Tuple[str, str]:
        kind = node.kind

        if kind == "Entero":
            return node.value or "0", "int"

        if kind == "Flotante":
            return node.value or "0.0", "float"

        if kind == "Cadena":
            return node.value or '""', "string"

        if kind == "Identificador":
            u_name = self._resolve_name(node.value or "")
            v_type = node.expr_type or self._lookup_var_type(u_name)
            return u_name, v_type

        if kind == "Asignacion":
            u_name = self._resolve_name(node.value or "")
            target_type = node.expr_type or self._lookup_var_type(u_name)
            rhs_place, rhs_type = self._gen_expr(node.children[0])
            rhs_place, _ = self.convert(rhs_place, rhs_type, target_type)
            self.emit("=", rhs_place, "", u_name)
            return u_name, target_type

        if kind == "OpUnaria":
            val_place, val_type = self._gen_expr(node.children[0])
            if self.fold_constants and val_type == "int" and self._is_int_literal(val_place):
                return str(-int(val_place)), "int"
            t = self.new_temp(val_type)
            self.emit("neg", val_place, "", t)
            return t, val_type

        if kind == "OpBinaria":
            op = node.value or ""
            left_place, left_type = self._gen_expr(node.children[0])
            right_place, right_type = self._gen_expr(node.children[1])

            # Promoción implícita si uno es float y el otro es int
            if left_type == "float" and right_type == "int":
                right_place, right_type = self.convert(right_place, "int", "float")
            elif left_type == "int" and right_type == "float":
                left_place, left_type = self.convert(left_place, "int", "float")

            if op in ("<", ">", "<=", ">=", "==", "!="):
                res_type = "int"
            elif node.expr_type and node.expr_type != "error":
                res_type = node.expr_type
            else:
                res_type = left_type

            folded = self._try_fold_binary(op, left_place, right_place, res_type)
            if folded is not None:
                return folded, res_type

            t = self.new_temp(res_type)
            self.emit(op, left_place, right_place, t)
            return t, res_type

        if kind == "Llamada":
            fname = node.value or ""
            expected_params = self.func_param_types.get(fname, [])

            # Evaluar TODOS los argumentos primero (evita mezclar params en llamadas anidadas)
            evaluated: List[Tuple[str, str]] = []
            for idx, arg_node in enumerate(node.children):
                a_place, a_type = self._gen_expr(arg_node)
                if idx < len(expected_params):
                    a_place, a_type = self.convert(a_place, a_type, expected_params[idx])
                evaluated.append((a_place, a_type))

            # Emitir todos los 'param' en orden
            for a_place, _ in evaluated:
                self.emit("param", a_place, "", "")

            ret_type = "void" if fname == "imprimir" else self.func_return_types.get(fname, "void")
            n_args = str(len(evaluated))

            if ret_type == "void" or discard_result:
                self.emit("call", fname, n_args, "")
                return "", ret_type

            t = self.new_temp(ret_type)
            self.emit("call", fname, n_args, t)
            return t, ret_type

        return "", "void"

    # ------------------------------------------------------------------
    # Formateo de salida (Tres Direcciones y Tabla de Cuádruplos)
    # ------------------------------------------------------------------

    def format_tac(self) -> str:
        """Imprime el código de tres direcciones numerado con sangría dentro de funciones."""
        lines: List[str] = []
        inside_func = False
        width = max(3, len(str(max(len(self.quads) - 1, 0))))

        for idx, q in enumerate(self.quads):
            text = q.format_tac()
            if q.op == "func":
                lines.append(f"{idx:>{width}}: {text}")
                inside_func = True
            elif q.op == "end_func":
                lines.append(f"{idx:>{width}}: {text}")
                inside_func = False
            elif q.op == "label":
                lines.append(f"{idx:>{width}}: {text}")
            else:
                indent = "    " if inside_func else ""
                lines.append(f"{idx:>{width}}: {indent}{text}")
        return "\n".join(lines)

    def format_quads_table(self) -> str:
        """Imprime la tabla completa de cuádruplos (--cuadruplos)."""
        headers = ("#", "op", "arg1", "arg2", "resultado")
        rows = [
            (str(i), q.op, q.arg1, q.arg2, q.result)
            for i, q in enumerate(self.quads)
        ]
        widths = [len(h) for h in headers]
        for row in rows:
            for c, val in enumerate(row):
                widths[c] = max(widths[c], len(val))

        header_line = " | ".join(f"{headers[i]:<{widths[i]}}" for i in range(5))
        sep_line = "-+-".join("-" * widths[i] for i in range(5))
        out = [header_line, sep_line]
        for row in rows:
            out.append(" | ".join(f"{row[i]:<{widths[i]}}" for i in range(5)))
        return "\n".join(out)
