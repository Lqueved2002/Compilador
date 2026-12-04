"""
Fase 4 (Parte B): Generador de Código Objeto en Ensamblador MIPS32 para MARS 4.5.
Traduce los cuádruplos producidos por intermedio.py a ensamblador MIPS32 ejecutable
con: java -jar Mars4_5.jar nc programa.asm

Incluye:
- Modelo de memoria de 8 bytes por valor (globales en .data, locales/params/temporales en $fp)
- Convención de llamadas completa con soporte de recursión y protección de desbordamiento (>1000)
- Operaciones aritméticas, comparaciones, menos unario, if_false, goto, imprimir(...)
- Detección en ejecución de: división entre cero, desbordamiento de pila y función sin return
- Extras: soporte completo de float (double en registros $f), string (+, ==, !=) y optimización peephole (--opt)
"""

from typing import Dict, List, Optional, Tuple
from intermedio import IntermediateCodeGenerator, Quad


class MIPSGenerator:
    """Traduce cuádruplos a ensamblador MIPS32 compatible con MARS 4.5."""

    def __init__(self, icg: IntermediateCodeGenerator, peephole: bool = False) -> None:
        self.icg = icg
        self.peephole = peephole

        self.data_lines: List[str] = []
        self.text_lines: List[str] = []

        # Tablas de literales en .data
        self.string_labels: Dict[str, str] = {}
        self.float_labels: Dict[str, str] = {}
        self._str_counter = 0
        self._flt_counter = 0

        # Control de rutinas auxiliares necesarias
        self._needs_concat = False
        self._needs_strequal = False
        self._needs_float_zero = False
        self._cmp_label_counter = 0

        # Mapa de direcciones por función: {func_name: {var_name: offset_str}}
        self.func_offsets: Dict[str, Dict[str, int]] = {}
        self.func_frame_size: Dict[str, int] = {}

        # Estado actual durante la emisión
        self._current_func: str = "__global__"
        self._pending_param_types: List[str] = []

    # ------------------------------------------------------------------
    # Utilidades de tipos y literales
    # ------------------------------------------------------------------

    @staticmethod
    def _sanitize(name: str) -> str:
        return name.replace(".", "_")

    @staticmethod
    def _is_int_lit(val: str) -> bool:
        if not val:
            return False
        if val[0] == "-":
            return len(val) > 1 and val[1:].isdigit()
        return val.isdigit()

    @staticmethod
    def _is_float_lit(val: str) -> bool:
        if not val or val.startswith('"') or "." not in val:
            return False
        try:
            float(val)
            return True
        except ValueError:
            return False

    @staticmethod
    def _is_string_lit(val: str) -> bool:
        return len(val) >= 2 and val[0] == '"' and val[-1] == '"'

    def _get_type(self, operand: str) -> str:
        if self._is_int_lit(operand):
            return "int"
        if self._is_float_lit(operand):
            return "float"
        if self._is_string_lit(operand):
            return "string"
        fn_vars = self.icg.func_var_types.get(self._current_func, {})
        if operand in fn_vars:
            return fn_vars[operand]
        if operand in self.icg.global_vars:
            return self.icg.global_vars[operand]
        return "int"

    def _intern_string(self, literal: str) -> str:
        """Registra una cadena literal (con comillas) en .data y retorna su etiqueta."""
        if literal not in self.string_labels:
            self._str_counter += 1
            lbl = f"str{self._str_counter}"
            self.string_labels[literal] = lbl
        return self.string_labels[literal]

    def _intern_float(self, literal: str) -> str:
        """Registra una constante double en .data y retorna su etiqueta."""
        key = str(float(literal))
        if key not in self.float_labels:
            self._flt_counter += 1
            lbl = f"__flt{self._flt_counter}"
            self.float_labels[key] = lbl
        return self.float_labels[key]

    def _new_cmp_label(self) -> str:
        self._cmp_label_counter += 1
        return f"__fcmp_{self._cmp_label_counter}"

    # ------------------------------------------------------------------
    # Cálculo de registros de activación (offsets respecto a $fp)
    # ------------------------------------------------------------------

    def _compute_frames(self) -> None:
        # Frame para temporales usados en código global (si los hay)
        global_temps = list(self.icg.func_var_types.get("__global__", {}).keys())
        g_offsets: Dict[str, int] = {}
        for i, name in enumerate(global_temps):
            g_offsets[name] = -8 * (i + 1)
        self.func_offsets["__global__"] = g_offsets
        self.func_frame_size["__global__"] = 8 * len(global_temps)

        # Frame para cada función declarada
        for fname, var_map in self.icg.func_var_types.items():
            if fname == "__global__":
                continue
            params = self.icg.func_param_names.get(fname, [])
            n = len(params)
            offsets: Dict[str, int] = {}

            # Parámetro k (0 = primero) en $fp + 16 + 8*(n - 1 - k)
            for k, pname in enumerate(params):
                offsets[pname] = 16 + 8 * (n - 1 - k)

            # Locales y temporales en $fp - 8*(i + 1)
            local_idx = 0
            param_set = set(params)
            for vname in var_map:
                if vname not in param_set:
                    offsets[vname] = -8 * (local_idx + 1)
                    local_idx += 1

            self.func_offsets[fname] = offsets
            self.func_frame_size[fname] = 8 * local_idx

    # ------------------------------------------------------------------
    # Carga y almacenamiento de operandos (int / string / float)
    # ------------------------------------------------------------------

    def _emit_inst(self, line: str) -> None:
        self.text_lines.append(line)

    def _load_word(self, operand: str, reg: str) -> None:
        """Carga un int o puntero a string en el registro 'reg'."""
        if self._is_int_lit(operand):
            self._emit_inst(f"    li {reg}, {operand}")
        elif self._is_string_lit(operand):
            lbl = self._intern_string(operand)
            self._emit_inst(f"    la {reg}, {lbl}")
        elif operand in self.func_offsets.get(self._current_func, {}):
            off = self.func_offsets[self._current_func][operand]
            self._emit_inst(f"    lw {reg}, {off}($fp)")
        elif operand in self.icg.global_vars:
            self._emit_inst(f"    lw {reg}, g_{self._sanitize(operand)}")
        else:
            self._emit_inst(f"    li {reg}, 0")

    def _store_word(self, operand: str, reg: str) -> None:
        """Guarda un int o puntero a string desde 'reg' en memoria."""
        if operand in self.func_offsets.get(self._current_func, {}):
            off = self.func_offsets[self._current_func][operand]
            self._emit_inst(f"    sw {reg}, {off}($fp)")
        elif operand in self.icg.global_vars:
            self._emit_inst(f"    sw {reg}, g_{self._sanitize(operand)}")

    def _load_double(self, operand: str, freg: str) -> None:
        """Carga un float (double de 64 bits) en el par de registros 'freg'."""
        if self._is_float_lit(operand):
            lbl = self._intern_float(operand)
            self._emit_inst(f"    l.d {freg}, {lbl}")
        elif self._is_int_lit(operand):
            lbl = self._intern_float(f"{operand}.0")
            self._emit_inst(f"    l.d {freg}, {lbl}")
        elif operand in self.func_offsets.get(self._current_func, {}):
            off = self.func_offsets[self._current_func][operand]
            self._emit_inst(f"    l.d {freg}, {off}($fp)")
        elif operand in self.icg.global_vars:
            self._emit_inst(f"    l.d {freg}, g_{self._sanitize(operand)}")

    def _store_double(self, operand: str, freg: str) -> None:
        """Guarda un float (double de 64 bits) desde 'freg' en memoria."""
        if operand in self.func_offsets.get(self._current_func, {}):
            off = self.func_offsets[self._current_func][operand]
            self._emit_inst(f"    s.d {freg}, {off}($fp)")
        elif operand in self.icg.global_vars:
            self._emit_inst(f"    s.d {freg}, g_{self._sanitize(operand)}")

    # ------------------------------------------------------------------
    # Generación completa del programa .asm
    # ------------------------------------------------------------------

    def generate(self) -> str:
        """Genera el archivo completo de ensamblador MIPS32 como cadena de texto."""
        self._compute_frames()

        # Pre-encabezado .text
        self._emit_inst(".text")
        self._emit_inst(".globl main")
        self._emit_inst("main:")
        self._emit_inst("    li $t0, -8")
        self._emit_inst("    and $sp, $sp, $t0          # alinea la pila a 8 bytes (para los double)")
        self._emit_inst("    move $fp, $sp")
        g_frame = self.func_frame_size.get("__global__", 0)
        if g_frame > 0:
            self._emit_inst(f"    addi $sp, $sp, -{g_frame}")

        # Traducir cada cuádruplo
        for q in self.icg.quads:
            self._translate_quad(q)

        # Rutinas de apoyo (errores + string si se usan)
        self._emit_runtime_routines()

        # Optimización peephole opcional (--opt)
        if self.peephole:
            self.text_lines = self._apply_peephole(self.text_lines)

        # Construir sección .data con todo lo recolectado
        self._build_data_section()

        return "\n".join(self.data_lines + [""] + self.text_lines) + "\n"

    # ------------------------------------------------------------------
    # Traducción de cada cuádruplo
    # ------------------------------------------------------------------

    def _translate_quad(self, q: Quad) -> None:
        op, a1, a2, res = q.op, q.arg1, q.arg2, q.result

        # Comentario con el cuádruplo original
        self._emit_inst(f"    # {q.format_tac()}")

        if op == "label":
            self._emit_inst(f"{res}:")
            return

        if op == "goto":
            self._emit_inst(f"    j {res}")
            return

        if op == "halt":
            self._emit_inst("    li $v0, 10")
            self._emit_inst("    syscall")
            return

        if op == "func":
            self._current_func = a1
            self._pending_param_types = []
            frame_sz = self.func_frame_size.get(a1, 0)
            self._emit_inst(f"f_{a1}:")
            self._emit_inst("    addi $sp, $sp, -16")
            self._emit_inst("    sw $ra, 8($sp)")
            self._emit_inst("    sw $fp, 0($sp)")
            self._emit_inst("    move $fp, $sp")
            if frame_sz > 0:
                self._emit_inst(f"    addi $sp, $sp, -{frame_sz}")
            self._emit_inst("    lw $t0, __depth")
            self._emit_inst("    addi $t0, $t0, 1")
            self._emit_inst("    sw $t0, __depth")
            self._emit_inst("    li $t1, 1000")
            self._emit_inst("    bgt $t0, $t1, __err_stack")
            return

        if op == "end_func":
            fname = self._current_func
            ret_type = self.icg.func_return_types.get(fname, "void")
            if ret_type != "void":
                self._emit_inst(f"    la $a0, __noret_{fname}")
                self._emit_inst("    j __error")
            self._emit_inst(f"f_{fname}_ret:")
            self._emit_inst("    lw $t0, __depth")
            self._emit_inst("    addi $t0, $t0, -1")
            self._emit_inst("    sw $t0, __depth")
            self._emit_inst("    move $sp, $fp")
            self._emit_inst("    lw $fp, 0($sp)")
            self._emit_inst("    lw $ra, 8($sp)")
            self._emit_inst("    addi $sp, $sp, 16")
            self._emit_inst("    jr $ra")
            self._current_func = "__global__"
            return

        if op == "return":
            fname = self._current_func
            ret_type = self.icg.func_return_types.get(fname, "void")
            if a1:
                if ret_type == "float":
                    self._load_double(a1, "$f0")
                else:
                    self._load_word(a1, "$v0")
            self._emit_inst(f"    j f_{fname}_ret")
            return

        if op == "param":
            p_type = self._get_type(a1)
            self._pending_param_types.append(p_type)
            self._emit_inst("    addi $sp, $sp, -8")
            if p_type == "float":
                self._load_double(a1, "$f0")
                self._emit_inst("    s.d $f0, 0($sp)")
            else:
                self._load_word(a1, "$t0")
                self._emit_inst("    sw $t0, 0($sp)")
            return

        if op == "call":
            n_args = int(a2) if a2 else 0
            # Tomar los tipos de los últimos n_args parámetros apilados
            arg_types = (
                self._pending_param_types[-n_args:] if n_args > 0 else []
            )
            if n_args > 0:
                del self._pending_param_types[-n_args:]

            if a1 == "imprimir":
                self._emit_imprimir(arg_types)
                return

            self._emit_inst(f"    jal f_{a1}")
            if n_args > 0:
                self._emit_inst(f"    addi $sp, $sp, {8 * n_args}           # saca los argumentos")
            if res:
                ret_type = self.icg.func_return_types.get(a1, "int")
                if ret_type == "float":
                    self._store_double(res, "$f0")
                else:
                    self._store_word(res, "$v0")
            return

        if op == "=":
            dest_type = self._get_type(res)
            if dest_type == "float":
                self._load_double(a1, "$f0")
                self._store_double(res, "$f0")
            else:
                self._load_word(a1, "$t0")
                self._store_word(res, "$t0")
            return

        if op == "itof":
            self._load_word(a1, "$t0")
            self._emit_inst("    mtc1 $t0, $f0")
            self._emit_inst("    cvt.d.w $f0, $f0")
            self._store_double(res, "$f0")
            return

        if op == "neg":
            t = self._get_type(a1)
            if t == "float":
                self._load_double(a1, "$f0")
                self._emit_inst("    neg.d $f0, $f0")
                self._store_double(res, "$f0")
            else:
                self._load_word(a1, "$t0")
                self._emit_inst("    neg $t0, $t0")
                self._store_word(res, "$t0")
            return

        if op == "if_false":
            t = self._get_type(a1)
            if t == "float":
                self._needs_float_zero = True
                self._load_double(a1, "$f0")
                self._emit_inst("    l.d $f2, __flt_zero")
                self._emit_inst("    c.eq.d $f0, $f2")
                self._emit_inst(f"    bc1t {res}")
            else:
                self._load_word(a1, "$t0")
                self._emit_inst(f"    beq $t0, $zero, {res}")
            return

        # Operaciones aritméticas (+, -, *, /)
        if op in ("+", "-", "*", "/"):
            t1 = self._get_type(a1)
            t2 = self._get_type(a2)

            if t1 == "string" and t2 == "string" and op == "+":
                self._needs_concat = True
                self._load_word(a1, "$a0")
                self._load_word(a2, "$a1")
                self._emit_inst("    jal __concat")
                self._store_word(res, "$v0")
                return

            if t1 == "float" or t2 == "float":
                self._load_double(a1, "$f0")
                self._load_double(a2, "$f2")
                if op == "+":
                    self._emit_inst("    add.d $f0, $f0, $f2")
                elif op == "-":
                    self._emit_inst("    sub.d $f0, $f0, $f2")
                elif op == "*":
                    self._emit_inst("    mul.d $f0, $f0, $f2")
                elif op == "/":
                    self._needs_float_zero = True
                    self._emit_inst("    l.d $f4, __flt_zero")
                    self._emit_inst("    c.eq.d $f2, $f4")
                    self._emit_inst("    bc1t __err_div")
                    self._emit_inst("    div.d $f0, $f0, $f2")
                self._store_double(res, "$f0")
                return

            # Enteros
            self._load_word(a1, "$t0")
            self._load_word(a2, "$t1")
            if op == "+":
                self._emit_inst("    add $t0, $t0, $t1")
            elif op == "-":
                self._emit_inst("    sub $t0, $t0, $t1")
            elif op == "*":
                self._emit_inst("    mul $t0, $t0, $t1")
            elif op == "/":
                self._emit_inst("    beq $t1, $zero, __err_div")
                self._emit_inst("    div $t0, $t1")
                self._emit_inst("    mflo $t0")
            self._store_word(res, "$t0")
            return

        # Operaciones de comparación (<, >, <=, >=, ==, !=)
        if op in ("<", ">", "<=", ">=", "==", "!="):
            t1 = self._get_type(a1)
            t2 = self._get_type(a2)

            if t1 == "string" and t2 == "string":
                self._needs_strequal = True
                self._load_word(a1, "$a0")
                self._load_word(a2, "$a1")
                self._emit_inst("    jal __strequal")
                if op == "!=":
                    self._emit_inst("    xori $t0, $v0, 1")
                else:
                    self._emit_inst("    move $t0, $v0")
                self._store_word(res, "$t0")
                return

            if t1 == "float" or t2 == "float":
                self._load_double(a1, "$f0")
                self._load_double(a2, "$f2")
                lbl_true = self._new_cmp_label()
                lbl_end = self._new_cmp_label()
                if op == "<":
                    self._emit_inst("    c.lt.d $f0, $f2")
                    branch = "bc1t"
                elif op == "<=":
                    self._emit_inst("    c.le.d $f0, $f2")
                    branch = "bc1t"
                elif op == ">":
                    self._emit_inst("    c.lt.d $f2, $f0")
                    branch = "bc1t"
                elif op == ">=":
                    self._emit_inst("    c.le.d $f2, $f0")
                    branch = "bc1t"
                elif op == "==":
                    self._emit_inst("    c.eq.d $f0, $f2")
                    branch = "bc1t"
                else:  # !=
                    self._emit_inst("    c.eq.d $f0, $f2")
                    branch = "bc1f"
                self._emit_inst(f"    {branch} {lbl_true}")
                self._emit_inst("    li $t0, 0")
                self._emit_inst(f"    j {lbl_end}")
                self._emit_inst(f"{lbl_true}:")
                self._emit_inst("    li $t0, 1")
                self._emit_inst(f"{lbl_end}:")
                self._store_word(res, "$t0")
                return

            # Enteros
            self._load_word(a1, "$t0")
            self._load_word(a2, "$t1")
            cmp_map = {
                "<": "slt",
                ">": "sgt",
                "<=": "sle",
                ">=": "sge",
                "==": "seq",
                "!=": "sne",
            }
            self._emit_inst(f"    {cmp_map[op]} $t0, $t0, $t1")
            self._store_word(res, "$t0")

    def _emit_imprimir(self, arg_types: List[str]) -> None:
        """Emite syscalls de MARS para imprimir argumentos separados por espacio + salto de línea."""
        n = len(arg_types)
        for k, t in enumerate(arg_types):
            off = 8 * (n - 1 - k)
            if t == "string":
                self._emit_inst(f"    lw $a0, {off}($sp)")
                self._emit_inst("    li $v0, 4                  # print_string")
                self._emit_inst("    syscall")
            elif t == "float":
                self._emit_inst(f"    l.d $f12, {off}($sp)")
                self._emit_inst("    li $v0, 3                  # print_double")
                self._emit_inst("    syscall")
            else:
                self._emit_inst(f"    lw $a0, {off}($sp)")
                self._emit_inst("    li $v0, 1                  # print_int")
                self._emit_inst("    syscall")

            if k < n - 1:
                self._emit_inst("    li $a0, 32")
                self._emit_inst("    li $v0, 11                 # espacio")
                self._emit_inst("    syscall")

        self._emit_inst("    li $a0, 10")
        self._emit_inst("    li $v0, 11                 # salto de linea")
        self._emit_inst("    syscall")
        if n > 0:
            self._emit_inst(f"    addi $sp, $sp, {8 * n}           # saca los argumentos")

    # ------------------------------------------------------------------
    # Rutinas de ejecución y sección .data
    # ------------------------------------------------------------------

    def _emit_runtime_routines(self) -> None:
        self._emit_inst("")
        self._emit_inst("# --- Rutinas de apoyo ---")
        self._emit_inst("__err_div:")
        self._emit_inst("    la $a0, __err_div_msg")
        self._emit_inst("    j __error")
        self._emit_inst("__err_stack:")
        self._emit_inst("    la $a0, __err_stack_msg")
        self._emit_inst("    j __error")
        self._emit_inst("__error:")
        self._emit_inst("    li $v0, 4")
        self._emit_inst("    syscall")
        self._emit_inst("    li $a0, 10")
        self._emit_inst("    li $v0, 11")
        self._emit_inst("    syscall")
        self._emit_inst("    li $v0, 10")
        self._emit_inst("    syscall")

        if self._needs_concat:
            self._emit_inst("")
            self._emit_inst("# Concatenacion de cadenas: $a0 + $a1 -> $v0")
            self._emit_inst("__concat:")
            self._emit_inst("    lw $v0, __str_ptr")
            self._emit_inst("    move $t2, $v0")
            self._emit_inst("__concat_l1:")
            self._emit_inst("    lb $t3, 0($a0)")
            self._emit_inst("    beq $t3, $zero, __concat_l2")
            self._emit_inst("    sb $t3, 0($t2)")
            self._emit_inst("    addi $a0, $a0, 1")
            self._emit_inst("    addi $t2, $t2, 1")
            self._emit_inst("    j __concat_l1")
            self._emit_inst("__concat_l2:")
            self._emit_inst("    lb $t3, 0($a1)")
            self._emit_inst("    sb $t3, 0($t2)")
            self._emit_inst("    addi $a1, $a1, 1")
            self._emit_inst("    addi $t2, $t2, 1")
            self._emit_inst("    bne $t3, $zero, __concat_l2")
            self._emit_inst("    sw $t2, __str_ptr")
            self._emit_inst("    jr $ra")

        if self._needs_strequal:
            self._emit_inst("")
            self._emit_inst("# Comparacion de cadenas: $a0 == $a1 -> $v0 (1 o 0)")
            self._emit_inst("__strequal:")
            self._emit_inst("__streq_loop:")
            self._emit_inst("    lb $t2, 0($a0)")
            self._emit_inst("    lb $t3, 0($a1)")
            self._emit_inst("    bne $t2, $t3, __streq_false")
            self._emit_inst("    beq $t2, $zero, __streq_true")
            self._emit_inst("    addi $a0, $a0, 1")
            self._emit_inst("    addi $a1, $a1, 1")
            self._emit_inst("    j __streq_loop")
            self._emit_inst("__streq_true:")
            self._emit_inst("    li $v0, 1")
            self._emit_inst("    jr $ra")
            self._emit_inst("__streq_false:")
            self._emit_inst("    li $v0, 0")
            self._emit_inst("    jr $ra")

    def _build_data_section(self) -> None:
        self.data_lines = [
            ".data",
            ".align 2",
            "__depth: .word 0",
            '__err_div_msg: .asciiz "[ERROR DE EJECUCION] Division entre cero"',
            '__err_stack_msg: .asciiz "[ERROR DE EJECUCION] Desbordamiento de pila: mas de 1000 llamadas anidadas"',
        ]

        # Mensajes de error por falta de return en funciones no-void
        for fname, rtype in self.icg.func_return_types.items():
            if rtype != "void":
                self.data_lines.append(
                    f'__noret_{fname}: .asciiz "[ERROR DE EJECUCION] La funcion \'{fname}\' termino sin retornar un valor"'
                )

        # Variables globales (8 bytes alineados a 8)
        if self.icg.global_vars:
            self.data_lines.append(".align 3")
            for gname in self.icg.global_vars:
                self.data_lines.append(f"g_{self._sanitize(gname)}: .space 8")

        # Constantes double (.align 3)
        if self._needs_float_zero or self.float_labels:
            self.data_lines.append(".align 3")
            if self._needs_float_zero:
                self.data_lines.append("__flt_zero: .double 0.0")
            for val_str, lbl in self.float_labels.items():
                self.data_lines.append(f"{lbl}: .double {val_str}")

        # Cadenas literales
        for lit, lbl in self.string_labels.items():
            self.data_lines.append(f"{lbl}: .asciiz {lit}")

        # Buffer para concatenación de strings (si se usa)
        if self._needs_concat:
            self.data_lines.append(".align 2")
            self.data_lines.append("__str_buf: .space 4096")
            self.data_lines.append("__str_ptr: .word __str_buf")

    # ------------------------------------------------------------------
    # Optimización mirilla (Peephole) opcional (--opt)
    # ------------------------------------------------------------------

    @staticmethod
    def _apply_peephole(lines: List[str]) -> List[str]:
        """Elimina pares redundantes sw $reg, addr seguido de lw $reg, addr."""
        optimized: List[str] = []
        last_store: Optional[Tuple[str, str]] = None  # (reg, addr)

        for line in lines:
            stripped = line.strip()
            if stripped.startswith("#"):
                optimized.append(line)
                continue
            if stripped.endswith(":"):
                # Una etiqueta rompe el flujo lineal
                last_store = None
                optimized.append(line)
                continue

            parts = stripped.split()
            if len(parts) >= 3 and parts[0] == "sw":
                reg = parts[1].rstrip(",")
                addr = parts[2]
                last_store = (reg, addr)
                optimized.append(line)
                continue

            if len(parts) >= 3 and parts[0] == "lw" and last_store is not None:
                reg = parts[1].rstrip(",")
                addr = parts[2]
                if (reg, addr) == last_store:
                    # Redundante: el registro ya contiene exactamente ese valor
                    continue

            last_store = None
            optimized.append(line)

        return optimized
