"""
Punto de entrada final del compilador (Fases 1, 2, 3 y 4 integradas).
Uso:
    python main.py <archivo_fuente> [--tokens] [--ast] [--cuadruplos] [--asm] [--opt]

Opciones:
    --tokens      Muestra todos los tokens reconocidos por el analizador léxico.
    --ast         Muestra el Árbol de Sintaxis Abstracta decorado con tipos.
    --cuadruplos  Muestra además la tabla completa de cuádruplos.
    --asm         Imprime el código ensamblador MIPS generado en consola.
    --opt         Activa plegado de constantes y optimización mirilla (peephole).

Código de salida:
    0 si la compilación terminó sin errores.
    1 si hubo errores léxicos, sintácticos, semánticos o de archivo.
"""

import os
import sys
from lexer import Lexer
from sintactico import Parser
from semantico import SemanticAnalyzer
from intermedio import IntermediateCodeGenerator
from mips import MIPSGenerator


def _configure_console() -> None:
    """Fuerza UTF-8 para que el AST y los acentos no rompan consolas Windows."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def main() -> None:
    _configure_console()
    args = sys.argv[1:]
    if not args:
        print(
            "Uso: python main.py <archivo_fuente> "
            "[--tokens] [--ast] [--cuadruplos] [--asm] [--opt]"
        )
        sys.exit(1)

    show_tokens = "--tokens" in args
    show_ast = "--ast" in args
    show_quads = "--cuadruplos" in args
    show_asm = "--asm" in args
    enable_opt = "--opt" in args

    files = [a for a in args if not a.startswith("--")]
    if not files:
        print("Error: Debe especificar la ruta de un archivo fuente.")
        sys.exit(1)

    filepath = files[0]
    try:
        # utf-8-sig elimina el BOM si el archivo fue guardado con Bloc de notas.
        with open(filepath, "r", encoding="utf-8-sig") as f:
            source_code = f.read()
    except UnicodeDecodeError:
        # Último recurso para archivos guardados en ANSI/Windows-1252.
        with open(filepath, "r", encoding="latin-1") as f:
            source_code = f.read()
    except FileNotFoundError:
        print(f"Error: No se encontró el archivo '{filepath}'.")
        sys.exit(1)
    except OSError as exc:
        print(f"Error al leer el archivo '{filepath}': {exc}")
        sys.exit(1)

    # 1. Análisis Léxico
    lexer = Lexer(source_code)
    tokens = lexer.tokenize()

    if show_tokens:
        print("=== ANÁLISIS LÉXICO ===")
        for event in lexer.events:
            print(event.format_output())
        print()
    elif lexer.errors:
        print("=== ANÁLISIS LÉXICO ===")
        for err in lexer.errors:
            print(err.format_output())
        print()

    # 2. Análisis Sintáctico
    parser = Parser(tokens)
    ast = parser.parse()

    if parser.errors:
        print("=== ANÁLISIS SINTÁCTICO ===")
        for err in parser.errors:
            print(err.format_output())
        print(f"Errores sintácticos: {len(parser.errors)}")
        print()
    else:
        print("=== ANÁLISIS SINTÁCTICO ===")
        print("Análisis sintáctico completado sin errores.")
        print()

    if lexer.errors or parser.errors:
        print("Análisis semántico omitido: corrija primero los errores anteriores.")
        total = len(lexer.errors) + len(parser.errors)
        print(f"Resultado: {total} error(es) encontrados")
        sys.exit(1)

    # 3. Análisis Semántico
    analyzer = SemanticAnalyzer()
    analyzer.analyze(ast)

    if show_ast:
        print("=== AST DECORADO ===")
        print(ast.format_tree(show_types=True))
        print()

    print("=== ANÁLISIS SEMÁNTICO ===")
    if analyzer.errors:
        for err in analyzer.errors:
            print(err.format_output())
    else:
        print("Análisis semántico completado sin errores.")

    if analyzer.warnings:
        for warn in analyzer.warnings:
            print(warn.format_output())

    print()
    print("=== TABLA DE SÍMBOLOS ===")
    print(analyzer.symtab.format_table())
    print()

    if analyzer.errors:
        print(f"Errores semánticos: {len(analyzer.errors)}")
        print(f"Resultado: {len(analyzer.errors)} error(es) encontrados")
        sys.exit(1)

    # 4A. Generación de Código Intermedio (Cuádruplos)
    icg = IntermediateCodeGenerator(fold_constants=enable_opt)
    icg.generate(ast)

    print("=== CÓDIGO INTERMEDIO (TRES DIRECCIONES) ===")
    print(icg.format_tac())
    print()

    if show_quads:
        print("=== CUÁDRUPLOS ===")
        print(icg.format_quads_table())
        print()

    # 4B. Generación de Ensamblador MIPS32
    mips_gen = MIPSGenerator(icg, peephole=enable_opt)
    asm_code = mips_gen.generate()

    base, _ = os.path.splitext(filepath)
    asm_path = f"{base}.asm"
    with open(asm_path, "w", encoding="utf-8") as out_f:
        out_f.write(asm_code)

    line_count = len(asm_code.splitlines())
    print("=== CÓDIGO MIPS ===")
    print(f"Ensamblador generado: {asm_path} ({line_count} líneas)")
    print(f"Para ejecutarlo:  java -jar Mars4_5.jar nc {asm_path}")

    if show_asm:
        print()
        print(asm_code)

    print()
    print("Resultado: COMPILACIÓN EXITOSA")


if __name__ == "__main__":
    main()
