import ast
import operator
import re
from decimal import Decimal, DecimalException

from django.core.exceptions import ValidationError


OPERATIONS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
NUMBERS = re.compile(r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)")


def parse_formula(formula):
    """Verifica la sintassi e restituisce l’albero delle operazioni consentite."""
    try:
        tree = ast.parse(formula, mode="eval").body
    except SyntaxError as exc:
        raise ValidationError("Inserisci una formula aritmetica valida.") from exc

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and NUMBERS.fullmatch(ast.get_source_segment(formula, node) or ""):
            continue
        if isinstance(node, ast.Name) and node.id in {"p", "v", "pv"}:
            continue
        if isinstance(node, ast.BinOp) and type(node.op) in OPERATIONS:
            continue
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            continue
        if type(node) in (*OPERATIONS, ast.Load, ast.UAdd, ast.USub):
            continue
        raise ValidationError("Usa solo numeri, parentesi, +, -, *, / e le variabili p, v, pv.")
    return tree


def evaluate_formula(formula, *, p, v, pv):
    """Calcola la tariffa netta in Decimal a partire da peso, volume e peso volumetrico."""
    variables = {"p": p, "v": v, "pv": pv}

    def value(node):
        """Restituisce il valore del nodo aritmetico già validato."""
        if isinstance(node, ast.Constant):
            return Decimal(ast.get_source_segment(formula, node))
        if isinstance(node, ast.Name):
            return variables[node.id]
        if isinstance(node, ast.UnaryOp):
            return -value(node.operand) if isinstance(node.op, ast.USub) else value(node.operand)
        return OPERATIONS[type(node.op)](value(node.left), value(node.right))

    tree = parse_formula(formula)
    try:
        result = value(tree)
    except DecimalException as exc:
        raise ValidationError("La formula non è calcolabile per questi dati di spedizione.") from exc
    if not result.is_finite() or not 0 <= result < Decimal("100000000"):
        raise ValidationError("La formula deve dare un importo compreso tra 0 e 100 milioni di euro esclusi.")
    return result


def validate_formula(formula):
    """Valida la sintassi e verifica subito le formule prive di variabili."""
    tree = parse_formula(formula)
    if not any(isinstance(node, ast.Name) for node in ast.walk(tree)):
        evaluate_formula(formula, p=Decimal(0), v=Decimal(0), pv=Decimal(0))
