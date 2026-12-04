"""
Fase 3: Analizador Semántico y Tabla de Símbolos con manejo de ámbitos.
Recorre el AST producido por sintactico.py, valida tipos, ámbitos, funciones
y sentencias, decora los nodos de expresión con su tipo calculado (node.expr_type)
para la Fase 4 y reporta errores y advertencias con su posición exacta.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional
from sintactico import ASTNode


@dataclass
class Symbol:
    """Entrada en la Tabla de Símbolos."""
    name: str
    category: str  # 'variable' | 'parametro' | 'funcion'
    data_type: str  # 'int' | 'float' | 'string' | 'void'
    scope: str
    line: int
    param_types: List[str] = field(default_factory=list)
    used: bool = False
    initialized: bool = False

    def display_type(self) -> str:
        if self.category == "funcion":
            params = ", ".join(self.param_types)
            return f"{self.data_type}({params})"
        return self.data_type


@dataclass
class SemanticError:
    """Error semántico con posición exacta."""
    message: str
    line: int
    column: int

    def format_output(self) -> str:
        return (
            f"[ERROR SEMÁNTICO] {self.message} en "
            f"Posición: [Línea {self.line}, Col {self.column}]"
        )


@dataclass
class SemanticWarning:
    """Advertencia semántica (no bloquea la compilación)."""
    message: str
    line: int
    column: int

    def format_output(self) -> str:
        if self.column > 0:
            return (
                f"[ADVERTENCIA] {self.message} en "
                f"Posición: [Línea {self.line}, Col {self.column}]"
            )
        return f"[ADVERTENCIA] {self.message} (Línea {self.line})"


class SymbolTable:
    """
    Tabla de símbolos basada en una pila de ámbitos anidados.
    Mantiene también un registro histórico (all_symbols) para imprimir
    todos los símbolos declarados al finalizar el análisis.
    """

    def __init__(self) -> None:
        self.scopes: List[Dict[str, Symbol]] = [{}]
        self.scope_names: List[str] = ["global"]
        self.all_symbols: List[Symbol] = []

    @property
    def current_scope_name(self) -> str:
        return self.scope_names[-1]

    def enter_scope(self, name: str) -> None:
        self.scopes.append({})
        self.scope_names.append(name)

    def exit_scope(self) -> Dict[str, Symbol]:
        self.scope_names.pop()
        return self.scopes.pop()

    def declare(self, symbol: Symbol) -> Optional[Symbol]:
        """
        Registra un símbolo en el ámbito actual.
        Si ya existía en el mismo ámbito, devuelve el símbolo previo sin sobrescribir.
        """
        current = self.scopes[-1]
        if symbol.name in current:
            return current[symbol.name]
        current[symbol.name] = symbol
        self.all_symbols.append(symbol)
        return None

    def lookup(self, name: str) -> Optional[Symbol]:
        """Busca un símbolo desde el ámbito actual hacia el ámbito global."""
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def format_table(self) -> str:
        """Formatea la tabla completa de símbolos en columnas alineadas."""
        headers = ("Nombre", "Categoría", "Tipo", "Ámbito", "Línea")
        rows = [
            (s.name, s.category, s.display_type(), s.scope, str(s.line))
            for s in self.all_symbols
        ]

        widths = [len(h) for h in headers]
        for row in rows:
            for i, col in enumerate(row):
                widths[i] = max(widths[i], len(col))

        header_line = (
            f"{headers[0]:<{widths[0]}} | {headers[1]:<{widths[1]}} | "
            f"{headers[2]:<{widths[2]}} | {headers[3]:<{widths[3]}} | {headers[4]}"
        )
        sep_line = (
            f"{'-' * widths[0]}-+-{'-' * widths[1]}-+-"
            f"{'-' * widths[2]}-+-{'-' * widths[3]}-+-{'-' * max(widths[4], 5)}"
        )
        lines = [header_line, sep_line]
        for row in rows:
            lines.append(
                f"{row[0]:<{widths[0]}} | {row[1]:<{widths[1]}} | "
                f"{row[2]:<{widths[2]}} | {row[3]:<{widths[3]}} | {row[4]}"
            )
        return "\n".join(lines)


class SemanticAnalyzer:
    """
    Analizador Semántico que recorre el AST mediante métodos visit_<TipoNodo>.
    Implementa todas las verificaciones obligatorias, las verificaciones extras,
    advertencias y decoración de tipos sobre los nodos del AST.
    """

    def __init__(self) -> None:
        self.symtab = SymbolTable()
        self.errors: List[SemanticError] = []
        self.warnings: List[SemanticWarning] = []
        self.current_function: Optional[Symbol] = None

    def _error(self, message: str, line: int, col: int) -> None:
        self.errors.append(SemanticError(message, line, col))

    def _warn(self, message: str, line: int, col: int = 0) -> None:
        self.warnings.append(SemanticWarning(message, line, col))

    @staticmethod
    def _is_numeric(t: str) -> bool:
        return t in ("int", "float")

    @staticmethod
    def _is_assignable(target: str, source: str) -> bool:
        """Verifica compatibilidad de asignación (incluyendo promoción int -> float)."""
        if target == "error" or source == "error":
            return True
        if target == source and target in ("int", "float", "string"):
            return True
        if target == "float" and source == "int":
            return True
        return False

    def _check_not_void_in_expr(self, node: ASTNode, expr_type: str) -> str:
        """Reporta error si se usa una llamada a función void dentro de una expresión."""
        if expr_type == "void":
            if node.kind == "Llamada":
                self._error(
                    f"La función '{node.value}' es de tipo 'void' y no puede usarse en una expresión",
                    node.line,
                    node.column,
                )
            else:
                self._error(
                    "Una expresión de tipo 'void' no puede usarse en este contexto",
                    node.line,
                    node.column,
                )
            return "error"
        return expr_type

    # ------------------------------------------------------------------
    # Despachador de visitas
    # ------------------------------------------------------------------

    def analyze(self, ast: ASTNode) -> None:
        """Ejecuta el análisis semántico completo sobre el nodo raíz del AST."""
        self.visit(ast)
        # Advertencias por variables declaradas que nunca se utilizaron
        for sym in self.symtab.all_symbols:
            if sym.category == "variable" and not sym.used:
                self._warn(
                    f"La variable '{sym.name}' (ámbito '{sym.scope}') fue declarada pero nunca se usa",
                    sym.line,
                )

    def visit(self, node: ASTNode) -> Optional[str]:
        method = getattr(self, f"visit_{node.kind}", None)
        if method is None:
            for child in node.children:
                self.visit(child)
            return None
        return method(node)

    # ------------------------------------------------------------------
    # Nodos de estructura del programa
    # ------------------------------------------------------------------

    def visit_Programa(self, node: ASTNode) -> None:
        for child in node.children:
            self.visit(child)

    def visit_Funcion(self, node: ASTNode) -> None:
        # node.value tiene formato "<tipo> <nombre>"
        parts = (node.value or "").split()
        ret_type = node.data_type or parts[0]
        func_name = parts[1] if len(parts) > 1 else parts[0]

        params_node: Optional[ASTNode] = None
        body_node: Optional[ASTNode] = None
        for child in node.children:
            if child.kind == "Parametros":
                params_node = child
            elif child.kind == "Bloque":
                body_node = child

        param_types: List[str] = []
        param_entries: List[tuple] = []
        if params_node is not None:
            for p in params_node.children:
                p_parts = (p.value or "").split()
                p_type = p.data_type or p_parts[0]
                p_name = p_parts[1] if len(p_parts) > 1 else p_parts[0]
                param_types.append(p_type)
                param_entries.append((p_name, p_type, p.line, p.column))

        # Registrar función en ámbito global antes de analizar su cuerpo (permite recursión)
        func_sym = Symbol(
            name=func_name,
            category="funcion",
            data_type=ret_type,
            scope=self.symtab.current_scope_name,
            line=node.line,
            param_types=param_types,
            used=True,
            initialized=True,
        )
        existing = self.symtab.declare(func_sym)
        if existing is not None:
            self._error(
                f"Función '{func_name}' ya declarada en este ámbito (Línea {existing.line})",
                node.line,
                node.column,
            )

        # Abrir ámbito de la función
        prev_func = self.current_function
        self.current_function = func_sym
        self.symtab.enter_scope(func_name)

        for p_name, p_type, p_line, p_col in param_entries:
            if p_type == "void":
                self._error(
                    f"El parámetro '{p_name}' no puede ser de tipo 'void'",
                    p_line,
                    p_col,
                )
            p_sym = Symbol(
                name=p_name,
                category="parametro",
                data_type=p_type,
                scope=self.symtab.current_scope_name,
                line=p_line,
                used=False,
                initialized=True,
            )
            prev_p = self.symtab.declare(p_sym)
            if prev_p is not None:
                self._error(
                    f"Parámetro '{p_name}' ya declarado en este ámbito (Línea {prev_p.line})",
                    p_line,
                    p_col,
                )

        # Analizar el cuerpo dentro del mismo ámbito de la función
        if body_node is not None:
            for stmt in body_node.children:
                self.visit(stmt)

        self.symtab.exit_scope()
        self.current_function = prev_func

    def visit_Declaracion(self, node: ASTNode) -> None:
        decl_type = node.data_type or node.value or "error"
        for var_node in node.children:
            var_name = var_node.value or ""
            if decl_type == "void":
                self._error(
                    f"La variable '{var_name}' no puede ser de tipo 'void'",
                    var_node.line,
                    var_node.column,
                )

            has_init = len(var_node.children) > 0
            init_type = None
            if has_init:
                init_expr = var_node.children[0]
                init_type = self.visit(init_expr) or "error"
                init_type = self._check_not_void_in_expr(init_expr, init_type)

            sym = Symbol(
                name=var_name,
                category="variable",
                data_type=decl_type,
                scope=self.symtab.current_scope_name,
                line=var_node.line,
                used=False,
                initialized=has_init,
            )
            existing = self.symtab.declare(sym)
            if existing is not None:
                self._error(
                    f"Variable '{var_name}' ya declarada en este ámbito (Línea {existing.line})",
                    var_node.line,
                    var_node.column,
                )

            if has_init and init_type is not None and init_type != "error" and decl_type != "void":
                if not self._is_assignable(decl_type, init_type):
                    self._error(
                        f"Tipos incompatibles: no se puede inicializar '{var_name}' de tipo '{decl_type}' con '{init_type}'",
                        var_node.line,
                        var_node.column,
                    )

    def visit_Bloque(self, node: ASTNode) -> None:
        scope_label = f"{self.symtab.current_scope_name} > bloque L{node.line}"
        self.symtab.enter_scope(scope_label)
        for stmt in node.children:
            self.visit(stmt)
        self.symtab.exit_scope()

    def visit_If(self, node: ASTNode) -> None:
        cond = node.children[0]
        cond_type = self.visit(cond) or "error"
        cond_type = self._check_not_void_in_expr(cond, cond_type)
        if cond_type != "error" and not self._is_numeric(cond_type):
            self._error(
                f"La condición del 'if' debe ser numérica, se encontró '{cond_type}'",
                cond.line,
                cond.column,
            )

        for branch in node.children[1:]:
            if branch.kind == "Else":
                for sub in branch.children:
                    self.visit(sub)
            else:
                self.visit(branch)

    def visit_While(self, node: ASTNode) -> None:
        cond = node.children[0]
        cond_type = self.visit(cond) or "error"
        cond_type = self._check_not_void_in_expr(cond, cond_type)
        if cond_type != "error" and not self._is_numeric(cond_type):
            self._error(
                f"La condición del 'while' debe ser numérica, se encontró '{cond_type}'",
                cond.line,
                cond.column,
            )

        if len(node.children) > 1:
            self.visit(node.children[1])

    def visit_For(self, node: ASTNode) -> None:
        # Cada 'for' abre un nuevo ámbito propio
        scope_label = f"{self.symtab.current_scope_name} > for L{node.line}"
        self.symtab.enter_scope(scope_label)

        init_node, cond_node, step_node = node.children[0], node.children[1], node.children[2]
        body_node = node.children[3] if len(node.children) > 3 else None

        if init_node.children:
            self.visit(init_node.children[0])

        if cond_node.children:
            cond_expr = cond_node.children[0]
            cond_type = self.visit(cond_expr) or "error"
            cond_type = self._check_not_void_in_expr(cond_expr, cond_type)
            if cond_type != "error" and not self._is_numeric(cond_type):
                self._error(
                    f"La condición del 'for' debe ser numérica, se encontró '{cond_type}'",
                    cond_expr.line,
                    cond_expr.column,
                )

        if step_node.children:
            self.visit(step_node.children[0])

        if body_node is not None:
            # El cuerpo se visita normalmente: si es un bloque, visit_Bloque
            # abre un ámbito interno al del 'for' (según la especificación).
            self.visit(body_node)

        self.symtab.exit_scope()

    def visit_Return(self, node: ASTNode) -> None:
        if self.current_function is None:
            self._error("'return' fuera de una función", node.line, node.column)
            return

        fn = self.current_function
        has_expr = len(node.children) > 0

        if fn.data_type == "void":
            if has_expr:
                self.visit(node.children[0])
                self._error(
                    f"La función '{fn.name}' es de tipo 'void' y no puede retornar un valor",
                    node.line,
                    node.column,
                )
        else:
            if not has_expr:
                self._error(
                    f"La función '{fn.name}' debe retornar un valor de tipo '{fn.data_type}'",
                    node.line,
                    node.column,
                )
            else:
                ret_expr = node.children[0]
                ret_type = self.visit(ret_expr) or "error"
                ret_type = self._check_not_void_in_expr(ret_expr, ret_type)
                if ret_type != "error" and not self._is_assignable(fn.data_type, ret_type):
                    self._error(
                        f"La función '{fn.name}' debe retornar '{fn.data_type}', se encontró '{ret_type}'",
                        node.line,
                        node.column,
                    )

    def visit_SentenciaVacia(self, node: ASTNode) -> None:
        return None

    def visit_SentenciaExpresion(self, node: ASTNode) -> None:
        if node.children:
            self.visit(node.children[0])

    # ------------------------------------------------------------------
    # Nodos de expresiones (calculan y guardan node.expr_type)
    # ------------------------------------------------------------------

    def visit_Entero(self, node: ASTNode) -> str:
        node.expr_type = "int"
        return "int"

    def visit_Flotante(self, node: ASTNode) -> str:
        node.expr_type = "float"
        return "float"

    def visit_Cadena(self, node: ASTNode) -> str:
        node.expr_type = "string"
        return "string"

    def visit_Identificador(self, node: ASTNode) -> str:
        name = node.value or ""
        sym = self.symtab.lookup(name)
        if sym is None:
            self._error(f"Variable '{name}' no declarada", node.line, node.column)
            node.expr_type = "error"
            return "error"

        if sym.category == "funcion":
            self._error(
                f"'{name}' es una función y no puede usarse como variable",
                node.line,
                node.column,
            )
            node.expr_type = "error"
            return "error"

        sym.used = True
        if not sym.initialized:
            self._warn(
                f"La variable '{name}' podría usarse antes de recibir un valor",
                node.line,
                node.column,
            )
        node.expr_type = sym.data_type
        return sym.data_type

    def visit_Asignacion(self, node: ASTNode) -> str:
        name = node.value or ""
        rhs_node = node.children[0]
        rhs_type = self.visit(rhs_node) or "error"
        rhs_type = self._check_not_void_in_expr(rhs_node, rhs_type)

        sym = self.symtab.lookup(name)
        if sym is None:
            self._error(f"Variable '{name}' no declarada", node.line, node.column)
            node.expr_type = "error"
            return "error"

        if sym.category == "funcion":
            self._error(
                f"'{name}' es una función y no puede asignársele un valor",
                node.line,
                node.column,
            )
            node.expr_type = "error"
            return "error"

        sym.used = True
        sym.initialized = True

        if rhs_type != "error" and not self._is_assignable(sym.data_type, rhs_type):
            self._error(
                f"Tipos incompatibles: no se puede asignar '{rhs_type}' a '{name}' de tipo '{sym.data_type}'",
                node.line,
                node.column,
            )
            node.expr_type = "error"
            return "error"

        node.expr_type = sym.data_type
        return sym.data_type

    def visit_OpUnaria(self, node: ASTNode) -> str:
        operand = node.children[0]
        op_type = self.visit(operand) or "error"
        op_type = self._check_not_void_in_expr(operand, op_type)

        if op_type == "error":
            node.expr_type = "error"
            return "error"

        if self._is_numeric(op_type):
            node.expr_type = op_type
            return op_type

        self._error(
            f"Operador unario '{node.value}' no aplicable a '{op_type}'",
            node.line,
            node.column,
        )
        node.expr_type = "error"
        return "error"

    def visit_OpBinaria(self, node: ASTNode) -> str:
        op = node.value or ""
        left_node, right_node = node.children[0], node.children[1]
        left_type = self.visit(left_node) or "error"
        left_type = self._check_not_void_in_expr(left_node, left_type)

        right_type = self.visit(right_node) or "error"
        right_type = self._check_not_void_in_expr(right_node, right_type)

        # Propagación silenciosa del tipo 'error' para evitar cascada
        if left_type == "error" or right_type == "error":
            node.expr_type = "error"
            return "error"

        # Advertencia por división entre la constante 0
        if op == "/":
            if (right_node.kind == "Entero" and right_node.value == "0") or (
                right_node.kind == "Flotante" and float(right_node.value or "1") == 0.0
            ):
                self._warn("División entre la constante 0", node.line, node.column)

        # Operadores aritméticos
        if op in ("+", "-", "*", "/"):
            if self._is_numeric(left_type) and self._is_numeric(right_type):
                result = "float" if ("float" in (left_type, right_type)) else "int"
                node.expr_type = result
                return result
            if op == "+" and left_type == "string" and right_type == "string":
                node.expr_type = "string"
                return "string"
            self._error(
                f"Operador '{op}' no aplicable entre '{left_type}' y '{right_type}'",
                node.line,
                node.column,
            )
            node.expr_type = "error"
            return "error"

        # Operadores relacionales (<, >, <=, >=)
        if op in ("<", ">", "<=", ">="):
            if self._is_numeric(left_type) and self._is_numeric(right_type):
                node.expr_type = "int"
                return "int"
            self._error(
                f"Operador '{op}' no aplicable entre '{left_type}' y '{right_type}'",
                node.line,
                node.column,
            )
            node.expr_type = "error"
            return "error"

        # Operadores de igualdad (==, !=)
        if op in ("==", "!="):
            if self._is_numeric(left_type) and self._is_numeric(right_type):
                node.expr_type = "int"
                return "int"
            if left_type == "string" and right_type == "string":
                node.expr_type = "int"
                return "int"
            self._error(
                f"Operador '{op}' no aplicable entre '{left_type}' y '{right_type}'",
                node.line,
                node.column,
            )
            node.expr_type = "error"
            return "error"

        node.expr_type = "error"
        return "error"

    def visit_Llamada(self, node: ASTNode) -> str:
        name = node.value or ""

        # Evaluar primero los argumentos
        arg_types: List[str] = []
        for arg in node.children:
            t = self.visit(arg) or "error"
            t = self._check_not_void_in_expr(arg, t)
            arg_types.append(t)

        # Función predefinida imprimir(...)
        if name == "imprimir":
            node.expr_type = "void"
            return "void"

        sym = self.symtab.lookup(name)
        if sym is None:
            self._error(f"Función '{name}' no declarada", node.line, node.column)
            node.expr_type = "error"
            return "error"

        if sym.category != "funcion":
            self._error(
                f"'{name}' es una variable y no puede llamarse como función",
                node.line,
                node.column,
            )
            node.expr_type = "error"
            return "error"

        expected = len(sym.param_types)
        received = len(arg_types)
        if expected != received:
            self._error(
                f"La función '{name}' espera {expected} argumento(s) pero recibió {received}",
                node.line,
                node.column,
            )
        else:
            for idx, (param_t, arg_t) in enumerate(zip(sym.param_types, arg_types)):
                if arg_t != "error" and not self._is_assignable(param_t, arg_t):
                    arg_node = node.children[idx]
                    self._error(
                        f"Argumento {idx + 1} de '{name}': tipos incompatibles, se esperaba '{param_t}' pero se recibió '{arg_t}'",
                        arg_node.line,
                        arg_node.column,
                    )

        node.expr_type = sym.data_type
        return sym.data_type
