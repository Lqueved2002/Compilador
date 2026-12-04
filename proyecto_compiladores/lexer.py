"""
Fase 1: Analizador Léxico (Scanner)
Diseñado para integrarse directamente con las Fases 2, 3 y 4 del compilador.
"""

from dataclasses import dataclass
from typing import List, Tuple, Union


@dataclass
class Token:
    """Representa un token reconocido por el analizador léxico."""
    type: str
    value: str
    line: int
    column: int

    def format_output(self) -> str:
        return (
            f"[TOKEN] Tipo: {self.type:<13} | "
            f"Lexema: {self.value!r:<12} | "
            f"Posición: [Línea {self.line}, Col {self.column}]"
        )


@dataclass
class LexicalError:
    """Representa un error léxico encontrado durante el escaneo."""
    message: str
    line: int
    column: int

    def format_output(self) -> str:
        return (
            f"[ERROR LÉXICO] {self.message} en "
            f"Posición: [Línea {self.line}, Col {self.column}]"
        )


# Palabras reservadas del lenguaje (Fases 1 a 4)
# Nota: 'imprimir' NO es palabra reservada; se reconoce como identificador (ID).
KEYWORDS = {
    "if": "PR_IF",
    "else": "PR_ELSE",
    "while": "PR_WHILE",
    "for": "PR_FOR",
    "return": "PR_RETURN",
    "int": "PR_INT",
    "float": "PR_FLOAT",
    "string": "PR_STRING",
    "void": "PR_VOID",
}

# Operadores de dos caracteres (se evalúan antes que los de uno)
TWO_CHAR_OPERATORS = {
    "==": "OP_EQ",
    "!=": "OP_NEQ",
    "<=": "OP_LE",
    ">=": "OP_GE",
}

# Operadores de un carácter
ONE_CHAR_OPERATORS = {
    "+": "OP_PLUS",
    "-": "OP_MINUS",
    "*": "OP_MULT",
    "/": "OP_DIV",
    "<": "OP_LT",
    ">": "OP_GT",
    "=": "OP_ASSIGN",
}

# Delimitadores
DELIMITERS = {
    "(": "DELIM_LPAREN",
    ")": "DELIM_RPAREN",
    "{": "DELIM_LBRACE",
    "}": "DELIM_RBRACE",
    ",": "DELIM_COMMA",
    ";": "DELIM_SEMI",
}


class Lexer:
    """
    Analizador léxico manual carácter por carácter.
    Mantiene el seguimiento exacto de línea y columna (base 1).
    """

    def __init__(self, code: str) -> None:
        # Algunos editores de Windows guardan UTF-8 con BOM; no es un carácter
        # del lenguaje y no debe reportarse como error léxico.
        if code.startswith("\ufeff"):
            code = code[1:]
        self.code: str = code
        self.length: int = len(code)
        self.pos: int = 0
        self.line: int = 1
        self.column: int = 1

        self.tokens: List[Token] = []
        self.errors: List[LexicalError] = []
        # Registro cronológico de tokens y errores para la salida de Fase 1
        self.events: List[Union[Token, LexicalError]] = []

    def _current(self) -> str:
        """Devuelve el carácter actual o '' si se llegó al final."""
        if self.pos >= self.length:
            return ""
        return self.code[self.pos]

    def _peek(self, offset: int = 1) -> str:
        """Mira hacia adelante 'offset' caracteres sin avanzar."""
        idx = self.pos + offset
        if idx >= self.length:
            return ""
        return self.code[idx]

    def _advance(self) -> str:
        """Consume y retorna el carácter actual, actualizando línea y columna."""
        ch = self._current()
        if not ch:
            return ""
        self.pos += 1
        if ch == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        return ch

    def _add_token(self, token_type: str, value: str, line: int, col: int) -> None:
        tok = Token(token_type, value, line, col)
        self.tokens.append(tok)
        self.events.append(tok)

    def _add_error(self, message: str, line: int, col: int) -> None:
        err = LexicalError(message, line, col)
        self.errors.append(err)
        self.events.append(err)

    def _skip_line_comment(self) -> None:
        """Ignora un comentario de una línea (// ...) hasta el salto de línea."""
        while self.pos < self.length and self._current() != "\n":
            self._advance()

    def _skip_block_comment(self, start_line: int, start_col: int) -> None:
        """Ignora un comentario multilínea (/* ... */) y reporta si queda sin cerrar."""
        # Consumir '/*'
        self._advance()
        self._advance()
        while self.pos < self.length:
            if self._current() == "*" and self._peek() == "/":
                self._advance()
                self._advance()
                return
            self._advance()
        # Si llegamos al final del archivo sin cerrar '*/'
        self._add_error("Comentario multilínea sin cerrar", start_line, start_col)

    def _read_identifier_or_keyword(self) -> None:
        """Reconoce un identificador o una palabra reservada."""
        start_line, start_col = self.line, self.column
        chars = []
        while self.pos < self.length and (self._current().isalnum() or self._current() == "_"):
            chars.append(self._advance())
        lexeme = "".join(chars)
        token_type = KEYWORDS.get(lexeme, "ID")
        self._add_token(token_type, lexeme, start_line, start_col)

    def _read_number(self) -> None:
        """Reconoce literales enteros (INT_LITERAL) y flotantes (FLOAT_LITERAL)."""
        start_line, start_col = self.line, self.column
        chars = []
        while self.pos < self.length and self._current().isdigit():
            chars.append(self._advance())

        is_float = False
        malformed = False

        if self._current() == ".":
            is_float = True
            chars.append(self._advance())
            if not self._current().isdigit():
                # Ejemplo: "12." sin dígitos decimales
                malformed = True
            else:
                while self.pos < self.length and self._current().isdigit():
                    chars.append(self._advance())
                # Ejemplo: "12.34.56" (segundo punto decimal)
                while self._current() == ".":
                    malformed = True
                    chars.append(self._advance())
                    while self.pos < self.length and self._current().isdigit():
                        chars.append(self._advance())

        lexeme = "".join(chars)
        if malformed:
            self._add_error(f"Número mal formado '{lexeme}'", start_line, start_col)
        elif is_float:
            self._add_token("FLOAT_LITERAL", lexeme, start_line, start_col)
        else:
            self._add_token("INT_LITERAL", lexeme, start_line, start_col)

    def _read_string(self) -> None:
        """Reconoce cadenas entre comillas dobles y detecta cadenas sin cerrar."""
        start_line, start_col = self.line, self.column
        chars = [self._advance()]  # Comilla de apertura '"'

        while self.pos < self.length:
            ch = self._current()
            if ch == "\n":
                # Cadena interrumpida por salto de línea sin cerrar
                self._add_error("Cadena sin cerrar", start_line, start_col)
                return
            if ch == "\\":
                # Secuencia de escape (ej. \", \n, \\)
                chars.append(self._advance())
                if self.pos < self.length and self._current() != "\n":
                    chars.append(self._advance())
                continue
            if ch == '"':
                chars.append(self._advance())  # Comilla de cierre '"'
                self._add_token("STRING_LITERAL", "".join(chars), start_line, start_col)
                return
            chars.append(self._advance())

        # Fin de archivo sin encontrar la comilla de cierre
        self._add_error("Cadena sin cerrar", start_line, start_col)

    def tokenize(self) -> List[Token]:
        """
        Escanea el código fuente completo y retorna la lista de tokens válidos.
        Los errores encontrados quedan registrados en self.errors y self.events.
        """
        self.pos = 0
        self.line = 1
        self.column = 1
        self.tokens = []
        self.errors = []
        self.events = []

        while self.pos < self.length:
            ch = self._current()

            # 1. Espacios en blanco, tabulaciones, saltos de línea
            if ch in (" ", "\t", "\r", "\n"):
                self._advance()
                continue

            # 2. Comentarios de una línea (//) y multilínea (/* ... */)
            if ch == "/" and self._peek() == "/":
                self._skip_line_comment()
                continue
            if ch == "/" and self._peek() == "*":
                self._skip_block_comment(self.line, self.column)
                continue

            # 3. Identificadores y palabras reservadas
            if ch.isalpha() or ch == "_":
                self._read_identifier_or_keyword()
                continue

            # 4. Números enteros y flotantes
            if ch.isdigit():
                self._read_number()
                continue

            # 5. Cadenas de texto (strings)
            if ch == '"':
                self._read_string()
                continue

            # 6. Operadores de dos caracteres (==, !=, <=, >=)
            start_line, start_col = self.line, self.column
            two_chars = ch + self._peek()
            if two_chars in TWO_CHAR_OPERATORS:
                self._advance()
                self._advance()
                self._add_token(TWO_CHAR_OPERATORS[two_chars], two_chars, start_line, start_col)
                continue

            # 7. Operadores de un carácter (+, -, *, /, <, >, =)
            if ch in ONE_CHAR_OPERATORS:
                self._advance()
                self._add_token(ONE_CHAR_OPERATORS[ch], ch, start_line, start_col)
                continue

            # 8. Delimitadores (, ), {, }, ,, ;
            if ch in DELIMITERS:
                self._advance()
                self._add_token(DELIMITERS[ch], ch, start_line, start_col)
                continue

            # 9. Cualquier otro carácter es un error léxico (modo recuperación: avanzar)
            self._advance()
            self._add_error(f"Carácter no reconocido '{ch}'", start_line, start_col)

        return self.tokens
