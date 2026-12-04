"""
Fase 2: Analizador Sintáctico Descendente Recursivo (Parser) y AST.
Reutiliza los tokens generados por lexer.py (Fase 1) y construye un AST
con información de línea y columna lista para las Fases 3 y 4.
"""

from dataclasses import dataclass, field
from typing import List, Optional
from lexer import Token


TYPE_TOKENS = {"PR_INT", "PR_FLOAT", "PR_STRING", "PR_VOID"}
STATEMENT_START_TOKENS = {
    "PR_INT",
    "PR_FLOAT",
    "PR_STRING",
    "PR_VOID",
    "PR_IF",
    "PR_WHILE",
    "PR_FOR",
    "PR_RETURN",
    "DELIM_LBRACE",
}


@dataclass
class ParseError(Exception):
    """Excepción y registro de un error sintáctico con su ubicación exacta."""
    message: str
    line: int
    column: int

    def format_output(self) -> str:
        return (
            f"[ERROR SINTÁCTICO] {self.message} en "
            f"Posición: [Línea {self.line}, Col {self.column}]"
        )


@dataclass
class ASTNode:
    """Nodo genérico del Árbol de Sintaxis Abstracta (AST)."""
    kind: str
    value: Optional[str] = None
    line: int = 0
    column: int = 0
    children: List["ASTNode"] = field(default_factory=list)
    # Campos auxiliares usados en Fases 3 y 4 (análisis semántico y generación de código)
    data_type: Optional[str] = None
    expr_type: Optional[str] = None

    def label(self, show_types: bool = False) -> str:
        base = f"{self.kind}: {self.value}" if self.value is not None else self.kind
        if show_types and self.expr_type:
            base += f" [{self.expr_type}]"
        return base

    def format_tree(
        self,
        prefix: str = "",
        is_last: bool = True,
        is_root: bool = True,
        show_types: bool = False,
    ) -> str:
        """Devuelve una representación jerárquica del AST con sangría y conectores."""
        lines: List[str] = []
        if is_root:
            lines.append(self.label(show_types=show_types))
            child_prefix = ""
        else:
            connector = "└── " if is_last else "├── "
            lines.append(f"{prefix}{connector}{self.label(show_types=show_types)}")
            child_prefix = prefix + ("    " if is_last else "│   ")

        for idx, child in enumerate(self.children):
            child_is_last = idx == len(self.children) - 1
            lines.append(
                child.format_tree(
                    prefix=child_prefix,
                    is_last=child_is_last,
                    is_root=False,
                    show_types=show_types,
                )
            )
        return "\n".join(lines)


class Parser:
    """
    Analizador sintáctico descendente recursivo con recuperación en Modo Pánico.
    Utiliza un máximo de 3 tokens de anticipación (lookahead) para distinguir
    declaraciones de funciones, declaraciones de variables y sentencias.
    """

    def __init__(self, tokens: List[Token]) -> None:
        self.tokens: List[Token] = tokens
        self.pos: int = 0
        self.errors: List[ParseError] = []

        if tokens:
            last = tokens[-1]
            self._eof_token = Token("EOF", "EOF", last.line, last.column + len(last.value))
        else:
            self._eof_token = Token("EOF", "EOF", 1, 1)

    # ------------------------------------------------------------------
    # Métodos auxiliares de navegación sobre la lista de tokens
    # ------------------------------------------------------------------

    def current(self) -> Token:
        """Devuelve el token actual (o EOF si ya se consumieron todos)."""
        if self.pos >= len(self.tokens):
            return self._eof_token
        return self.tokens[self.pos]

    def peek(self, offset: int = 1) -> Token:
        """Mira hacia adelante 'offset' tokens sin consumir."""
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self._eof_token
        return self.tokens[idx]

    def check(self, *token_types: str) -> bool:
        """Retorna True si el token actual coincide con alguno de los tipos dados."""
        return self.current().type in token_types

    def advance(self) -> Token:
        """Consume y devuelve el token actual."""
        tok = self.current()
        if self.pos < len(self.tokens):
            self.pos += 1
        return tok

    def expect(self, token_type: str, expected_desc: str) -> Token:
        """
        Verifica que el token actual sea del tipo esperado; si no lo es,
        lanza ParseError indicando qué se esperaba y qué se encontró.
        """
        tok = self.current()
        if tok.type == token_type:
            return self.advance()
        raise ParseError(
            f"Se esperaba '{expected_desc}' pero se encontró '{tok.value}'",
            tok.line,
            tok.column,
        )

    def _expect_semicolon(self) -> None:
        """
        Consume ';' si está presente; si falta, reporta el error sin consumir
        el token siguiente (para no perder el inicio de la próxima sentencia).
        """
        tok = self.current()
        if tok.type == "DELIM_SEMI":
            self.advance()
            return
        self._record_error(
            ParseError(
                f"Se esperaba ';' pero se encontró '{tok.value}'",
                tok.line,
                tok.column,
            )
        )

    def _record_error(self, err: ParseError) -> None:
        self.errors.append(err)

    def synchronize(self) -> None:
        """
        Recuperación de errores en Modo Pánico:
        descarta tokens hasta un punto de sincronización (';', '}' o inicio de sentencia).
        """
        while not self.check("EOF"):
            if self.check("DELIM_SEMI"):
                self.advance()
                return
            if self.check("DELIM_RBRACE"):
                return
            if self.current().type in STATEMENT_START_TOKENS:
                return
            self.advance()

    # ------------------------------------------------------------------
    # Regla inicial: programa
    # ------------------------------------------------------------------

    def parse(self) -> ASTNode:
        """Analiza el programa completo y devuelve el nodo raíz 'Programa'."""
        root = ASTNode("Programa", line=1, column=1)
        while not self.check("EOF"):
            start_pos = self.pos
            try:
                node = self.declaration_or_statement()
                if node is not None:
                    root.children.append(node)
            except ParseError as err:
                self._record_error(err)
                self.synchronize()
                # Evitar bucle infinito si synchronize() no avanzó
                if self.pos == start_pos and not self.check("EOF"):
                    self.advance()
        return root

    def declaration_or_statement(self) -> Optional[ASTNode]:
        """Distingue entre declaración de función, declaración de variable o sentencia."""
        if self.current().type in TYPE_TOKENS:
            # Lookahead de 3 tokens: TIPO ID '(' => declaración de función
            if self.peek(1).type == "ID" and self.peek(2).type == "DELIM_LPAREN":
                return self.function_declaration()
            return self.variable_declaration()
        return self.statement()

    # ------------------------------------------------------------------
    # Declaraciones de funciones y variables
    # ------------------------------------------------------------------

    def function_declaration(self) -> ASTNode:
        type_tok = self.advance()  # int | float | string | void
        name_tok = self.expect("ID", "identificador")
        self.expect("DELIM_LPAREN", "(")

        params_node = ASTNode("Parametros", line=name_tok.line, column=name_tok.column)
        if not self.check("DELIM_RPAREN"):
            while True:
                if self.current().type not in TYPE_TOKENS:
                    tok = self.current()
                    raise ParseError(
                        f"Se esperaba un tipo de parámetro pero se encontró '{tok.value}'",
                        tok.line,
                        tok.column,
                    )
                p_type = self.advance()
                p_name = self.expect("ID", "identificador de parámetro")
                params_node.children.append(
                    ASTNode(
                        "Parametro",
                        value=f"{p_type.value} {p_name.value}",
                        line=p_name.line,
                        column=p_name.column,
                        data_type=p_type.value,
                    )
                )
                if self.check("DELIM_COMMA"):
                    self.advance()
                else:
                    break

        self.expect("DELIM_RPAREN", ")")
        body = self.block()

        func_node = ASTNode(
            "Funcion",
            value=f"{type_tok.value} {name_tok.value}",
            line=name_tok.line,
            column=name_tok.column,
            data_type=type_tok.value,
        )
        if params_node.children:
            func_node.children.append(params_node)
        func_node.children.append(body)
        return func_node

    def variable_declaration(self, require_semi: bool = True) -> ASTNode:
        type_tok = self.advance()  # int | float | string | void
        decl_node = ASTNode(
            "Declaracion",
            value=type_tok.value,
            line=type_tok.line,
            column=type_tok.column,
            data_type=type_tok.value,
        )

        while True:
            name_tok = self.expect("ID", "identificador")
            var_node = ASTNode(
                "Variable",
                value=name_tok.value,
                line=name_tok.line,
                column=name_tok.column,
                data_type=type_tok.value,
            )
            if self.check("OP_ASSIGN"):
                self.advance()
                init_expr = self.expression()
                var_node.children.append(init_expr)
            decl_node.children.append(var_node)

            if self.check("DELIM_COMMA"):
                self.advance()
            else:
                break

        if require_semi:
            self._expect_semicolon()

        return decl_node

    # ------------------------------------------------------------------
    # Bloques y sentencias
    # ------------------------------------------------------------------

    def block(self) -> ASTNode:
        lbrace = self.expect("DELIM_LBRACE", "{")
        block_node = ASTNode("Bloque", line=lbrace.line, column=lbrace.column)

        while not self.check("DELIM_RBRACE", "EOF"):
            start_pos = self.pos
            try:
                if self.current().type in TYPE_TOKENS:
                    # En caso de declaración de variable dentro de bloque
                    node = self.variable_declaration()
                else:
                    node = self.statement()
                if node is not None:
                    block_node.children.append(node)
            except ParseError as err:
                self._record_error(err)
                self.synchronize()
                if self.pos == start_pos and not self.check("DELIM_RBRACE", "EOF"):
                    self.advance()

        self.expect("DELIM_RBRACE", "}")
        return block_node

    def statement(self) -> Optional[ASTNode]:
        tok = self.current()

        if tok.type == "DELIM_LBRACE":
            return self.block()
        if tok.type == "PR_IF":
            return self.if_statement()
        if tok.type == "PR_ELSE":
            # Caso específico: 'else' sin 'if' correspondiente
            self.advance()
            self._record_error(
                ParseError("'else' sin 'if' correspondiente", tok.line, tok.column)
            )
            # Consumir la rama huérfana si existe para continuar el análisis
            if not self.check("EOF", "DELIM_RBRACE"):
                return self.statement()
            return None
        if tok.type == "PR_WHILE":
            return self.while_statement()
        if tok.type == "PR_FOR":
            return self.for_statement()
        if tok.type == "PR_RETURN":
            return self.return_statement()
        if tok.type == "DELIM_SEMI":
            semi = self.advance()
            return ASTNode("SentenciaVacia", line=semi.line, column=semi.column)

        return self.expression_statement()

    def if_statement(self) -> ASTNode:
        if_tok = self.advance()  # 'if'
        self.expect("DELIM_LPAREN", "(")
        condition = self.expression()
        self.expect("DELIM_RPAREN", ")")
        then_branch = self.statement()

        if_node = ASTNode("If", line=if_tok.line, column=if_tok.column)
        if_node.children.append(condition)
        if then_branch is not None:
            if_node.children.append(then_branch)

        if self.check("PR_ELSE"):
            else_tok = self.advance()
            else_branch = self.statement()
            if else_branch is not None:
                else_wrapper = ASTNode("Else", line=else_tok.line, column=else_tok.column)
                else_wrapper.children.append(else_branch)
                if_node.children.append(else_wrapper)

        return if_node

    def while_statement(self) -> ASTNode:
        while_tok = self.advance()  # 'while'
        self.expect("DELIM_LPAREN", "(")
        condition = self.expression()
        self.expect("DELIM_RPAREN", ")")
        body = self.statement()

        node = ASTNode("While", line=while_tok.line, column=while_tok.column)
        node.children.append(condition)
        if body is not None:
            node.children.append(body)
        return node

    def for_statement(self) -> ASTNode:
        for_tok = self.advance()  # 'for'
        self.expect("DELIM_LPAREN", "(")

        # 1. Inicialización (opcional): declaración sin ';' o expresión
        init_node = ASTNode("ForInit", line=for_tok.line, column=for_tok.column)
        if not self.check("DELIM_SEMI"):
            if self.current().type in TYPE_TOKENS:
                init_node.children.append(self.variable_declaration(require_semi=False))
            else:
                init_node.children.append(self.expression())
        self.expect("DELIM_SEMI", ";")

        # 2. Condición (opcional)
        cond_node = ASTNode("ForCond", line=for_tok.line, column=for_tok.column)
        if not self.check("DELIM_SEMI"):
            cond_node.children.append(self.expression())
        self.expect("DELIM_SEMI", ";")

        # 3. Paso / actualización (opcional)
        step_node = ASTNode("ForPaso", line=for_tok.line, column=for_tok.column)
        if not self.check("DELIM_RPAREN"):
            step_node.children.append(self.expression())
        self.expect("DELIM_RPAREN", ")")

        body = self.statement()

        for_node = ASTNode("For", line=for_tok.line, column=for_tok.column)
        for_node.children.extend([init_node, cond_node, step_node])
        if body is not None:
            for_node.children.append(body)
        return for_node

    def return_statement(self) -> ASTNode:
        ret_tok = self.advance()  # 'return'
        node = ASTNode("Return", line=ret_tok.line, column=ret_tok.column)
        if not self.check("DELIM_SEMI", "DELIM_RBRACE", "EOF"):
            node.children.append(self.expression())
        self._expect_semicolon()
        return node

    def expression_statement(self) -> ASTNode:
        tok = self.current()
        expr = self.expression()
        self._expect_semicolon()
        node = ASTNode("SentenciaExpresion", line=tok.line, column=tok.column)
        node.children.append(expr)
        return node

    # ------------------------------------------------------------------
    # Expresiones (precedencia de menor a mayor)
    # ------------------------------------------------------------------

    def expression(self) -> ASTNode:
        return self.assignment()

    def assignment(self) -> ASTNode:
        # Asociativa a la derecha: ID '=' asignacion
        if self.check("ID") and self.peek(1).type == "OP_ASSIGN":
            id_tok = self.advance()
            self.advance()  # '='
            rhs = self.assignment()
            node = ASTNode(
                "Asignacion",
                value=id_tok.value,
                line=id_tok.line,
                column=id_tok.column,
            )
            node.children.append(rhs)
            return node
        return self.equality()

    def equality(self) -> ASTNode:
        # Asociativa a la izquierda: ==, !=
        node = self.relational()
        while self.check("OP_EQ", "OP_NEQ"):
            op_tok = self.advance()
            right = self.relational()
            node = ASTNode(
                "OpBinaria",
                value=op_tok.value,
                line=op_tok.line,
                column=op_tok.column,
                children=[node, right],
            )
        return node

    def relational(self) -> ASTNode:
        # Asociativa a la izquierda: <, >, <=, >=
        node = self.additive()
        while self.check("OP_LT", "OP_GT", "OP_LE", "OP_GE"):
            op_tok = self.advance()
            right = self.additive()
            node = ASTNode(
                "OpBinaria",
                value=op_tok.value,
                line=op_tok.line,
                column=op_tok.column,
                children=[node, right],
            )
        return node

    def additive(self) -> ASTNode:
        # Asociativa a la izquierda: +, -
        node = self.multiplicative()
        while self.check("OP_PLUS", "OP_MINUS"):
            op_tok = self.advance()
            right = self.multiplicative()
            node = ASTNode(
                "OpBinaria",
                value=op_tok.value,
                line=op_tok.line,
                column=op_tok.column,
                children=[node, right],
            )
        return node

    def multiplicative(self) -> ASTNode:
        # Asociativa a la izquierda: *, /
        node = self.unary()
        while self.check("OP_MULT", "OP_DIV"):
            op_tok = self.advance()
            right = self.unary()
            node = ASTNode(
                "OpBinaria",
                value=op_tok.value,
                line=op_tok.line,
                column=op_tok.column,
                children=[node, right],
            )
        return node

    def unary(self) -> ASTNode:
        # Menos unario: -unaria
        if self.check("OP_MINUS"):
            op_tok = self.advance()
            operand = self.unary()
            return ASTNode(
                "OpUnaria",
                value=op_tok.value,
                line=op_tok.line,
                column=op_tok.column,
                children=[operand],
            )
        return self.primary()

    def primary(self) -> ASTNode:
        tok = self.current()

        if tok.type == "INT_LITERAL":
            self.advance()
            return ASTNode("Entero", value=tok.value, line=tok.line, column=tok.column)

        if tok.type == "FLOAT_LITERAL":
            self.advance()
            return ASTNode("Flotante", value=tok.value, line=tok.line, column=tok.column)

        if tok.type == "STRING_LITERAL":
            self.advance()
            return ASTNode("Cadena", value=tok.value, line=tok.line, column=tok.column)

        if tok.type == "ID":
            self.advance()
            # Llamada a función: ID '(' [args] ')'
            if self.check("DELIM_LPAREN"):
                self.advance()  # '('
                call_node = ASTNode(
                    "Llamada",
                    value=tok.value,
                    line=tok.line,
                    column=tok.column,
                )
                if not self.check("DELIM_RPAREN"):
                    while True:
                        call_node.children.append(self.expression())
                        if self.check("DELIM_COMMA"):
                            self.advance()
                        else:
                            break
                self.expect("DELIM_RPAREN", ")")
                return call_node
            return ASTNode("Identificador", value=tok.value, line=tok.line, column=tok.column)

        if tok.type == "DELIM_LPAREN":
            self.advance()  # '('
            expr = self.expression()
            self.expect("DELIM_RPAREN", ")")
            return expr

        raise ParseError(
            f"Se esperaba una expresión pero se encontró '{tok.value}'",
            tok.line,
            tok.column,
        )
