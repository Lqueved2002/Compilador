# Proyecto Final de Compiladores

Compilador completo para un lenguaje imperativo tipado estilo C, implementado en **Python puro** (sin PLY, ANTLR, Flex ni librerías externas de análisis). Recibe un archivo fuente, ejecuta las cuatro fases de compilación en orden y genera un archivo `.asm` en **MIPS32** ejecutable en el simulador **MARS 4.5**.

## Integrantes

- Luis Fernando Quevedo Vanegas
- Miguel Angel Molina Cruz

## Manual de usuario

### Requisitos

- **Python 3.8 o superior** (sin dependencias externas).
- **Java 8 o superior** y **`Mars4_5.jar`** para ejecutar el ensamblador generado.

### Compilar un programa

```bash
python main.py tests/caso_valido.txt
```

Esto ejecuta las cuatro fases y, si no hay errores, genera `tests/caso_valido.asm` junto al archivo fuente. El programa termina con **código de salida `0`** si la compilación fue exitosa y **`1`** si hubo errores.

Opciones disponibles (se pueden combinar en cualquier orden):

| Opción | Descripción |
| :--- | :--- |
| `--tokens` | Imprime la lista completa de tokens y errores léxicos (Fase 1) |
| `--ast` | Imprime el Árbol de Sintaxis Abstracta decorado con tipos (Fases 2 y 3) |
| `--cuadruplos` | Imprime la tabla de cuádruplos además del código de tres direcciones (Fase 4A) |
| `--asm` | Imprime el código ensamblador MIPS32 generado en consola (Fase 4B) |
| `--opt` | Activa plegado de constantes y optimización mirilla `sw`/`lw` (extras) |

Ejemplo combinando opciones:

```bash
python main.py tests/caso_valido.txt --tokens --ast --cuadruplos --asm
```

### Ejecutar en MARS 4.5

Desde consola:

```bash
java -jar Mars4_5.jar nc tests/caso_valido.asm
```

La bandera `nc` oculta el aviso de copyright de MARS para mostrar únicamente la salida del programa.

Desde la interfaz gráfica: abrir `Mars4_5.jar`, ir a **File → Open** y seleccionar el archivo `.asm`, presionar **Assemble** (`F3`) y luego **Run** (`F5`). La salida aparece en la pestaña **Run I/O**.

## Estructura del proyecto

```text
main.py          Punto de entrada: coordina las 4 fases y las opciones CLI
lexer.py         Fase 1: analizador léxico carácter por carácter
sintactico.py    Fase 2: parser descendente recursivo + AST
semantico.py     Fase 3: tabla de símbolos con pila de ámbitos + verificación de tipos
intermedio.py    Fase 4A: código de tres direcciones y tabla de cuádruplos
mips.py          Fase 4B: generador de ensamblador MIPS32 para MARS 4.5
GRAMATICA.md     Gramática formal en EBNF, precedencia y recuperación de errores
tests/
  caso_valido.txt            Promedio de 3 notas con funciones
  caso_valido.asm            Ensamblador MIPS32 generado para caso_valido.txt
  caso_valido_salida.txt     Salida completa del compilador con --cuadruplos
  caso_recursion.txt         Función recursiva (factorial) dentro de un ciclo for
  caso_recursion.asm         Ensamblador MIPS32 generado para caso_recursion.txt
  caso_error_division.txt    Provoca una división entre cero en tiempo de ejecución
  caso_error_division.asm    Ensamblador MIPS32 generado para caso_error_division.txt
  capturas/                  Capturas de MARS 4.5 ejecutando los tres casos
  presentacion/              Casos listos para la defensa (éxito, errores y extras)
```

## Resumen de las fases

```text
código fuente ──[lexer]──> tokens ──[sintactico]──> AST ──[semantico]──> AST decorado + tabla de símbolos
              ──[intermedio]──> cuádruplos ──[mips]──> programa.asm ──> MARS 4.5
```

| Fase | Entrada | Salida | Errores que detecta |
| :--- | :--- | :--- | :--- |
| 1. Léxico | Código fuente | Lista de `Token` | Carácter no reconocido, número mal formado, cadena o comentario sin cerrar |
| 2. Sintáctico | Tokens | AST (`ASTNode`) | Tokens faltantes o inesperados, `else` sin `if` (recupera en modo pánico) |
| 3. Semántico | AST | AST decorado (`expr_type`) + Tabla de Símbolos | Variables/funciones no declaradas, redeclaraciones, tipos incompatibles, argumentos, `return` |
| 4A. Intermedio | AST decorado | Cuádruplos (tres direcciones) | — |
| 4B. MIPS | Cuádruplos | Archivo `.asm` | División entre cero, recursión infinita y función sin `return` (en ejecución) |

El análisis semántico y la generación de código solo se ejecutan si el análisis léxico y el sintáctico terminaron sin errores.

## Fase 1: Análisis léxico

`lexer.py` implementa un escáner manual carácter por carácter (`Lexer(code).tokenize()`) con seguimiento exacto de `line` y `column` (base 1), incluyendo comentarios de una línea (`// ...`) y multilínea (`/* ... */`). Los operadores de dos caracteres se evalúan antes que los de uno, y ante cualquier error léxico el escáner lo reporta y continúa procesando el resto del archivo.

| Categoría | Tipos de token |
| :--- | :--- |
| Palabras reservadas | `PR_INT`, `PR_FLOAT`, `PR_STRING`, `PR_VOID`, `PR_IF`, `PR_ELSE`, `PR_WHILE`, `PR_FOR`, `PR_RETURN` |
| Identificadores | `ID` |
| Literales | `INT_LITERAL`, `FLOAT_LITERAL`, `STRING_LITERAL` |
| Operadores aritméticos | `OP_PLUS` (`+`), `OP_MINUS` (`-`), `OP_MULT` (`*`), `OP_DIV` (`/`) |
| Operadores relacionales | `OP_EQ` (`==`), `OP_NEQ` (`!=`), `OP_LT` (`<`), `OP_GT` (`>`), `OP_LE` (`<=`), `OP_GE` (`>=`) |
| Asignación | `OP_ASSIGN` (`=`) |
| Delimitadores | `DELIM_LPAREN`, `DELIM_RPAREN`, `DELIM_LBRACE`, `DELIM_RBRACE`, `DELIM_COMMA`, `DELIM_SEMI` |
| Ignorados | espacios, tabulaciones, saltos de línea, `// ...`, `/* ... */` |

## Fase 2: Análisis sintáctico

`sintactico.py` implementa un parser **descendente recursivo** (`parser = Parser(tokens); ast = parser.parse()`), con un método por cada regla de `GRAMATICA.md` y un máximo de 3 tokens de anticipación (`lookahead`) para distinguir funciones (`tipo ID '('`), declaraciones de variables (`tipo ID`) y asignaciones (`ID '='`).

- **Sin recursión por la izquierda:** los operadores binarios usan bucles `while` para asociar a la izquierda (`a - b - 1`); la asignación es recursiva a la derecha (`a = b = c = 0`).
- **Recuperación en Modo Pánico (`synchronize()`):** descarta tokens hasta `;`, `}` o el inicio de una nueva sentencia para reportar múltiples errores en una sola corrida.
- **Nota de nombrado:** se llama `sintactico.py` y no `parser.py` para evitar colisiones con el módulo estándar `parser` de Python 3.8 y 3.9.

Ejemplo de AST para `int x = factorial(5);`:

```text
Programa
└── Declaracion: int
    └── Variable: x
        └── Llamada: factorial
            └── Entero: 5
```

## Fase 3: Análisis semántico

`semantico.py` recorre el AST mediante métodos `visit_<TipoNodo>`, construye la `SymbolTable` como una pila de ámbitos (`global` → función → bloque `{ }` / `for`), valida las 6 verificaciones obligatorias más las verificaciones y advertencias opcionales, y guarda el tipo calculado de cada expresión en `node.expr_type`.

- **Búsqueda y ocultamiento (*shadowing*):** `lookup()` busca desde el ámbito más interno hacia `global`, permitiendo redeclarar en bloques internos y bloqueando duplicados en el mismo ámbito.
- **Recursión y predefinidas:** cada función se registra antes de analizar su cuerpo; `imprimir(...)` es predefinida de tipo `void` y acepta cualquier cantidad y tipo de argumentos.
- **Anti-cascada:** una expresión con error adopta el tipo interno `'error'` y se propaga en silencio para no duplicar mensajes.

| Operación | Regla / Resultado |
| :--- | :--- |
| `int op int` (`+ - * /`) | `int` |
| `int op float` / `float op float` | `float` (promoción implícita) |
| `string + string` | `string` (concatenación) |
| Relacionales (`< > <= >=`) | Numéricos → `int` (`1` o `0`) |
| Igualdad (`== !=`) | Numéricos o `string` con `string` → `int` |
| Menos unario (`-`) | `int` o `float` → mismo tipo |
| Asignación / inicialización | `int <- int`, `float <- int/float`, `string <- string`; `int <- float` es error |
| Condiciones (`if`, `while`, `for`) | Numéricas (`int` o `float`) |

## Fase 4, parte A: Código intermedio

`intermedio.py` traduce el AST decorado a código de tres direcciones representado como cuádruplos `(op, arg1, arg2, resultado)`. Usa `node.expr_type` para insertar conversiones `itof`, renombra variables ocultadas por *shadowing* (`limite` → `limite.1`) y evalúa todos los argumentos de una llamada antes de emitir los `param` para soportar llamadas anidadas.

### Conjunto de instrucciones

| Cuádruplo | Tres direcciones | Significado |
| :--- | :--- | :--- |
| `(=, a, -, x)` | `x = a` | Copia / asignación |
| `(op, a, b, t)` con `+ - * /` | `t = a op b` | Operación aritmética |
| `(op, a, b, t)` con `< > <= >= == !=` | `t = a op b` | Comparación (`1` verdadero, `0` falso) |
| `(neg, a, -, t)` | `t = -a` | Menos unario |
| `(itof, a, -, t)` | `t = (float) a` | Conversión implícita `int -> float` |
| `(label, -, -, L)` | `L:` | Etiqueta |
| `(goto, -, -, L)` | `goto L` | Salto incondicional |
| `(if_false, a, -, L)` | `if_false a goto L` | Salta a `L` si `a` vale `0` |
| `(param, a, -, -)` | `param a` | Pasa un argumento |
| `(call, f, n, t)` | `t = call f, n` | Llama a `f` con `n` argumentos |
| `(return, a, -, -)` | `return a` | Retorna (`a` es opcional) |
| `(func, f, params, -)` | `func f(p1, p2):` | Inicio de una función |
| `(end_func, -, -, -)` | `end_func` | Fin de una función |
| `(halt, -, -, -)` | `halt` | Fin del programa |

### Ejemplo comentado (`tests/caso_valido.txt`)

Salida completa guardada en `tests/caso_valido_salida.txt`:

```text
  0: call main, 0              # punto de entrada al main del programa fuente
  1: halt                      # termina la ejecución cuando main retorna
  2: func promedio(n1, n2, n3):
  3:     t1 = n1 + n2          # cada operación genera un temporal nuevo
  4:     t2 = t1 + n3          # asociatividad a la izquierda
  5:     t3 = t2 / 3           # división entera
  6:     return t3
  7: end_func
  8: func aprobado(nota):
  9:     t4 = nota >= 6        # la comparación deja 1 o 0
 10:     if_false t4 goto L1   # si es falsa, salta la rama then
 11:     return 1
 12: L1:
 13:     return 0
 14: end_func
```

## Fase 4, parte B: Código objeto (MIPS32)

`mips.py` traduce cada cuádruplo a ensamblador MIPS32 y guarda el resultado en `<archivo>.asm`. Cada cuádruplo aparece como comentario `# ...` antes de sus instrucciones.

### Modelo de memoria y convención de llamadas

- Variables globales en `.data` (`g_<nombre>`); cadenas literales en `.asciiz`; parámetros, locales y temporales en la pila respecto a `$fp`, ocupando **8 bytes** por valor (`int` usa los primeros 4 bytes; `float` usa los 8 bytes como `double`).
- `param a`: reserva 8 bytes en la pila (`$sp -= 8`) y almacena el valor.
- `call f, n`: ejecuta `jal f_<nombre>`; al regresar libera los argumentos (`addi $sp, $sp, 8*n`) y toma el resultado de `$v0` (o `$f0` para `float`).
- `return a`: coloca el valor en `$v0` (o `$f0`) y salta al epílogo `f_<nombre>_ret`, que restaura `$sp`, `$fp` y `$ra` y ejecuta `jr $ra`.

Prólogo estándar de cada función:

```asm
addi $sp, $sp, -16
sw   $ra, 8($sp)
sw   $fp, 0($sp)
move $fp, $sp
addi $sp, $sp, -8*L          # L = locales + temporales de la función
```

Registro de activación de `promedio(n1, n2, n3)` (direcciones altas arriba):

```text
            +--------------------------+
 $fp + 32   | n1  (parámetro 0)        |  <- puestos por el llamador con "param"
 $fp + 24   | n2  (parámetro 1)        |
 $fp + 16   | n3  (parámetro 2)        |
            +--------------------------+
 $fp + 8    | $ra guardado             |  <- prólogo de la función
 $fp + 0    | $fp del llamador         |  <-- $fp
            +--------------------------+
 $fp - 8    | t1                       |  <- locales y temporales
 $fp - 16   | t2                       |
 $fp - 24   | t3                       |  <-- $sp
            +--------------------------+
```

En general: el parámetro `k` de `n` se ubica en `$fp + 16 + 8*(n-1-k)` y el local o temporal `i` en `$fp - 8*(i+1)`. Como cada llamada crea su propio registro de activación, la recursión funciona de forma natural.

### Traducción de operaciones

| Cuádruplo | Instrucciones MIPS32 |
| :--- | :--- |
| `t = a + b` | `lw $t0, a` / `lw $t1, b` / `add $t0, $t0, $t1` / `sw $t0, t` |
| `t = a - b`, `t = a * b` | igual, usando `sub` o `mul` |
| `t = a / b` | `beq $t1, $zero, __err_div` / `div $t0, $t1` / `mflo $t0` |
| `t = a < b` (y demás comparaciones) | `slt`, `sgt`, `sle`, `sge`, `seq`, `sne` |
| `t = -a` | `lw $t0, a` / `neg $t0, $t0` / `sw $t0, t` |
| `if_false a goto L` | `lw $t0, a` / `beq $t0, $zero, L` |

*(Las constantes enteras se cargan con `li` en lugar de `lw`.)*

### Errores de ejecución detectados en MARS

| Situación | Mensaje |
| :--- | :--- |
| División entre cero | `[ERROR DE EJECUCION] Division entre cero` |
| Más de 1000 llamadas anidadas | `[ERROR DE EJECUCION] Desbordamiento de pila: mas de 1000 llamadas anidadas` |
| Función no-`void` que termina sin `return` | `[ERROR DE EJECUCION] La funcion 'nombre' termino sin retornar un valor` |

### Extras opcionales incluidos

- **Plegado de constantes** (`--opt`): evalúa expresiones entre constantes en tiempo de compilación (ej. `2 * 3 + 4` → `10`).
- **Optimización mirilla / peephole** (`--opt`): elimina pares redundantes `sw`/`lw` sobre la misma dirección.
- **Soporte de `float` en MIPS:** operaciones `double` en registros `$f` (`l.d`, `s.d`, `add.d`, `cvt.d.w`, `c.lt.d`, `bc1t`).
- **Soporte de `string` en MIPS:** concatenación (`+` mediante `__concat`) y comparación (`==`, `!=` mediante `__strequal`).
- **Verificaciones y advertencias extra en Fase 3:** condiciones no numéricas, tipos de argumentos, funciones `void` en expresiones, advertencias `[ADVERTENCIA]` y `--ast` decorado.

## Casos de prueba

| Caso | Salida esperada en MARS 4.5 | Captura |
| :--- | :--- | :--- |
| `tests/caso_valido.txt` | `Nota 1: 8`, `Nota 2: 9`, `Nota 3: 7`, `Promedio: 8`, `Estado: Aprobado` | `tests/capturas/caso_valido.png` |
| `tests/caso_recursion.txt` | `Tabla de factoriales:` y `Factorial de 1 = 1` hasta `Factorial de 6 = 720` | `tests/capturas/caso_recursion.png` |
| `tests/caso_error_division.txt` | `Antes de dividir` y `[ERROR DE EJECUCION] Division entre cero` | `tests/capturas/caso_error_division.png` |

### Casos para la presentación (`tests/presentacion/`)

| Archivo | Qué demuestra |
| :--- | :--- |
| `exito.txt` | Programa válido completo con funciones, `if/else`, `while`, `for` y recursión (corre en MARS) |
| `error_lexico.txt` | Caracteres inválidos, número mal formado, cadena y comentario sin cerrar |
| `error_sintactico.txt` | 6 errores sintácticos de distinto tipo en una sola corrida (modo pánico) |
| `error_semantico.txt` | Las 6 verificaciones obligatorias + extras en una sola corrida |
| `error_ejecucion_division.txt` | División entre cero en MARS |
| `error_ejecucion_recursion.txt` | Recursión infinita (> 1000 llamadas) en MARS |
| `error_ejecucion_sin_return.txt` | Función `int` que termina sin `return` en MARS |
| `extras.txt` | Demostración en MARS de plegado de constantes, `float`, `string` y mirilla (`--opt`) |
