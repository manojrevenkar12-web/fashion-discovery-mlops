"""
Claims are written after the dev run, committed, and checked once against the held-out run. A check compares two
terms; a term is a sum of products of numbers and dotted paths into the results, e.g.
`designs.full.clean_share - designs.llm_only.clean_share >= 0.25`.
"""
from __future__ import annotations

import re


def _lookup(res: dict, path: str) -> float:
    node = res
    for part in path.split("."):
        node = node[part] if isinstance(node, dict) else node[int(part)]
    if isinstance(node, bool):
        return float(node)
    if not isinstance(node, (int, float)):
        raise ValueError(f"{path} is not a number")
    return float(node)


def _product(res: dict, text: str) -> float:
    out = 1.0
    for f in text.split("*"):
        f = f.strip()
        try:
            out *= float(f)
        except ValueError:
            out *= _lookup(res, f)
    return out


def _term(res: dict, text: str) -> float:
    parts = re.split(r"\s+([+-])\s+", text.strip())
    total = _product(res, parts[0])
    for i in range(1, len(parts), 2):
        total += (1 if parts[i] == "+" else -1) * _product(res, parts[i + 1])
    return total


def evaluate(res: dict, claims: list[dict]) -> list[dict]:
    out = []
    for c in claims:
        m = re.match(r"^(.+?)\s*(<=|>=|<|>|==)\s*(.+)$", c["check"])
        if not m:
            raise ValueError(f"bad check in {c['id']}")
        lhs, rhs = _term(res, m.group(1)), _term(res, m.group(3))
        holds = {"<=": lhs <= rhs, ">=": lhs >= rhs, "<": lhs < rhs, ">": lhs > rhs, "==": lhs == rhs}[m.group(2)]
        out.append({**c, "holds": holds, "lhs": lhs, "rhs": rhs})
    return out
