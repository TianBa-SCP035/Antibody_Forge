"""得率正向公式。只接受数字、小数点、加减乘除、括号和变量 mRNA，不用 eval。

公式结果是 LNP 量。能化成 a*mRNA+b 且 a 不为 0 时，mRNA=(LNP-b)/a。
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

_MRNA_LIMIT = 64
_EXACT_NUMBER = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)$")


class FormulaError(ValueError):
    pass


def parse_lnp_amount(value: Any) -> Fraction | None:
    """单次免疫量整段都是数字才拿来当 LNP 量。"""
    if value is None or isinstance(value, bool):
        return None
    text = str(value).strip()
    if not text or not _EXACT_NUMBER.fullmatch(text):
        return None
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        return None


def require_invertible(formula: str) -> None:
    coefficient, _constant = parse_affine(formula)
    if coefficient == 0:
        raise FormulaError("这个公式反推不了")


def reverse_mrna(formula: str, lnp: Fraction) -> str:
    coefficient, constant = parse_affine(formula)
    if coefficient == 0:
        raise FormulaError("这个公式反推不了")
    result = (lnp - constant) / coefficient
    text = format_fraction(result)
    if text is None:
        raise FormulaError("除不尽")
    if len(text) > _MRNA_LIMIT:
        raise FormulaError("反推结果放不下")
    return text


def parse_affine(formula: str) -> tuple[Fraction, Fraction]:
    tokens = _tokenize(str(formula or ""))
    if not tokens:
        raise FormulaError("公式不能空")
    parser = _Parser(tokens)
    value = parser.expr()
    if parser.peek() is not None:
        raise FormulaError("公式不完整")
    return value


def format_fraction(value: Fraction) -> str | None:
    """有限小数才写成字符串。循环小数算除不尽。"""
    if not _finite_decimal(value):
        return None
    sign = "-" if value < 0 else ""
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    places = max(twos, fives)
    scaled = abs(value.numerator) * (10 ** places) // value.denominator
    digits = str(scaled).zfill(places + 1 if places else 1)
    if places:
        digits = f"{digits[:-places]}.{digits[-places:]}".rstrip("0").rstrip(".")
    if not digits or digits == "-0":
        digits = "0"
    if digits == "0":
        return "0"
    return sign + digits


def _finite_decimal(value: Fraction) -> bool:
    denominator = value.denominator
    while denominator % 2 == 0:
        denominator //= 2
    while denominator % 5 == 0:
        denominator //= 5
    return denominator == 1


def _tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        if char.isspace():
            index += 1
            continue
        if text.startswith("mRNA", index):
            tokens.append("mRNA")
            index += 4
            continue
        if char.isdigit() or (char == "." and index + 1 < length and text[index + 1].isdigit()):
            start = index
            saw_dot = char == "."
            if saw_dot:
                index += 1
            while index < length and text[index].isdigit():
                index += 1
            if index < length and text[index] == ".":
                if saw_dot:
                    raise FormulaError("公式只能有数字、小数点、加减乘除、括号和 mRNA")
                index += 1
                if index >= length or not text[index].isdigit():
                    raise FormulaError("公式只能有数字、小数点、加减乘除、括号和 mRNA")
                while index < length and text[index].isdigit():
                    index += 1
            tokens.append(text[start:index])
            continue
        if char in "+-*/()":
            tokens.append(char)
            index += 1
            continue
        raise FormulaError("公式只能有数字、小数点、加减乘除、括号和 mRNA")
    return tokens


class _Parser:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.index = 0

    def peek(self) -> str | None:
        if self.index >= len(self.tokens):
            return None
        return self.tokens[self.index]

    def pop(self) -> str:
        token = self.peek()
        if token is None:
            raise FormulaError("公式不完整")
        self.index += 1
        return token

    def expr(self) -> tuple[Fraction, Fraction]:
        left = self.term()
        while self.peek() in {"+", "-"}:
            operator = self.pop()
            right = self.term()
            if operator == "+":
                left = (left[0] + right[0], left[1] + right[1])
            else:
                left = (left[0] - right[0], left[1] - right[1])
        return left

    def term(self) -> tuple[Fraction, Fraction]:
        left = self.factor()
        while self.peek() in {"*", "/"}:
            operator = self.pop()
            right = self.factor()
            left = _multiply(left, right) if operator == "*" else _divide(left, right)
        return left

    def factor(self) -> tuple[Fraction, Fraction]:
        token = self.peek()
        if token in {"+", "-"}:
            operator = self.pop()
            value = self.factor()
            if operator == "-":
                return (-value[0], -value[1])
            return value
        if token == "(":
            self.pop()
            value = self.expr()
            if self.peek() != ")":
                raise FormulaError("公式不完整")
            self.pop()
            return value
        if token == "mRNA":
            self.pop()
            return (Fraction(1), Fraction(0))
        if token is not None and (token[:1].isdigit() or token.startswith(".")):
            number = self.pop()
            return (Fraction(0), Fraction(number))
        raise FormulaError("公式不完整" if token is None else "公式只能有数字、小数点、加减乘除、括号和 mRNA")


def _multiply(left: tuple[Fraction, Fraction], right: tuple[Fraction, Fraction]) -> tuple[Fraction, Fraction]:
    left_coeff, left_const = left
    right_coeff, right_const = right
    if left_coeff != 0 and right_coeff != 0:
        raise FormulaError("这个公式反推不了")
    return (
        left_coeff * right_const + right_coeff * left_const,
        left_const * right_const,
    )


def _divide(left: tuple[Fraction, Fraction], right: tuple[Fraction, Fraction]) -> tuple[Fraction, Fraction]:
    left_coeff, left_const = left
    right_coeff, right_const = right
    if right_coeff == 0 and right_const == 0:
        raise FormulaError("除以 0")
    if right_coeff != 0:
        raise FormulaError("这个公式反推不了")
    return (left_coeff / right_const, left_const / right_const)
