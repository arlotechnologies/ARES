"""Safe math calculator. Parses expressions with ast — never calls eval() or exec()."""
from __future__ import annotations

import ast
import math
import operator

CONNECTOR = {
    "name": "calculator",
    "title": "Calculator",
    "description": "Evaluate math expressions safely, including sqrt, trig, and log.",
    "note": "Supports +, -, *, /, **, //, %, sqrt, sin, cos, tan, log, abs, round, pi, e.",
}

_OPERATORS: dict[type, object] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
}

_FUNCTIONS: dict[str, object] = {
    "sqrt": math.sqrt,
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "log": math.log,
    "abs": abs,
    "round": round,
}

_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
}


def _safe_eval(node: ast.AST) -> float | int:
    """Recursively evaluate an AST node, allowing only safe math operations."""
    if isinstance(node, ast.Expression):
        return _safe_eval(node.body)

    # Numbers
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value

    # Named constants (pi, e)
    if isinstance(node, ast.Name) and node.id in _CONSTANTS:
        return _CONSTANTS[node.id]

    # Unary operators (-x, +x)
    if isinstance(node, ast.UnaryOp):
        op = _OPERATORS.get(type(node.op))
        if op is None:
            raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
        return op(_safe_eval(node.operand))

    # Binary operators (x + y, x ** y, …)
    if isinstance(node, ast.BinOp):
        op = _OPERATORS.get(type(node.op))
        if op is None:
            raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
        left = _safe_eval(node.left)
        right = _safe_eval(node.right)
        # Guard against absurdly large exponents
        if isinstance(node.op, ast.Pow) and isinstance(right, (int, float)) and abs(right) > 10000:
            raise ValueError("Exponent too large")
        return op(left, right)

    # Function calls — sqrt(x), sin(x), …
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        fn = _FUNCTIONS.get(node.func.id)
        if fn is None:
            raise ValueError(f"Unknown function: {node.func.id}")
        call_args = [_safe_eval(a) for a in node.args]
        return fn(*call_args)

    raise ValueError(f"Unsupported expression element: {type(node).__name__}")


def _calculate(expression: str) -> float | int:
    tree = ast.parse(expression.strip(), mode="eval")
    return _safe_eval(tree)


def register(api) -> None:
    def run(args, ctx):
        expr = args["expression"]
        try:
            result = _calculate(expr)
        except ZeroDivisionError:
            raise api.fail("Division by zero.")
        except (ValueError, TypeError, SyntaxError) as exc:
            raise api.fail(f"I couldn't evaluate that: {exc}")
        # Format nicely: drop trailing .0 for whole numbers
        if isinstance(result, float) and result == int(result) and abs(result) < 1e15:
            result = int(result)
        return api.ok(f"{expr} = {result}", data=result)

    api.tool(
        name="calculate",
        description="Evaluate a math expression safely (supports sqrt, sin, cos, tan, log, abs, round, pi, e)",
        risk="read_only", permission=None, run=run,
        preview=lambda a: f"Calculate {a.get('expression', '')}?",
        params={"expression": {"type": "string", "maxLength": 500}},
        required=("expression",),
        examples=("what's 12 * 8 + 3", "calculate sqrt(144)", "sin(pi / 2)"),
    )
