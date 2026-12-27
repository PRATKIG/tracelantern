"""Read a trace back and show it."""

from __future__ import annotations

import html
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Span:
    id: str
    parent: str
    name: str
    kind: str
    start: float
    end: float | None = None
    error: str = ""
    data: dict = field(default_factory=dict)
    children: list[Span] = field(default_factory=list)

    @property
    def seconds(self) -> float:
        return max((self.end if self.end is not None else self.start) - self.start, 0.0)

    @property
    def tokens(self) -> tuple[int, int]:
        return int(self.data.get("input_tokens") or 0), int(self.data.get("output_tokens") or 0)

    def walk(self, depth: int = 0):
        yield self, depth
        for child in self.children:
            yield from child.walk(depth + 1)


class Prices:
    """Prices per million tokens, from a file you keep: {"model": {"input": 1.0, "output": 4.0}}."""

    def __init__(self, table: dict | None = None):
        self.table = table or {}

    @classmethod
    def load(cls, path: str | Path | None) -> Prices:
        return cls(json.loads(Path(path).read_text()) if path else None)

    def cost(self, span: Span) -> float | None:
        """None means the price is unknown, which is not the same as free."""
        if not any(span.tokens):
            return 0.0
        price = self.table.get(span.data.get("model"))
        return (span.tokens[0] * price["input"] + span.tokens[1] * price["output"]) / 1e6 if price else None


def load(path: str | Path) -> list[Span]:
    """Return the top-level spans. A last line that was cut off by a crash is skipped."""
    spans: dict[str, Span] = {}
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, 1):
        try:
            item = json.loads(line)
        except ValueError:
            if number == len(lines):
                break
            raise ValueError(f"{path}, line {number}: not a trace record") from None
        if item["event"] == "start":
            spans[item["id"]] = Span(item["id"], item["parent"], item["name"], item["kind"], item["at"], data=item["data"])
        elif item["id"] in spans:
            span = spans[item["id"]]
            span.end, span.error, span.data = item["at"], item["error"], span.data | item["data"]
    roots = []
    for span in spans.values():
        (spans[span.parent].children if span.parent in spans else roots).append(span)
    return roots


def totals(roots: list[Span], prices: Prices) -> dict:
    """Add up calls, time, tokens and cost for every model and tool."""
    groups: dict = defaultdict(lambda: {"calls": 0, "errors": 0, "seconds": 0.0, "input": 0, "output": 0, "cost": 0.0})
    for root in roots:
        for span, _ in root.walk():
            group = groups[span.kind, span.data.get("model") or span.name]
            group["calls"] += 1
            group["errors"] += bool(span.error)
            group["seconds"] += span.seconds
            group["input"] += span.tokens[0]
            group["output"] += span.tokens[1]
            cost = prices.cost(span)
            group["cost"] = None if cost is None or group["cost"] is None else group["cost"] + cost
    return dict(groups)


def total_cost(roots: list[Span], prices: Prices) -> tuple[float, bool]:
    costs = [prices.cost(s) for root in roots for s, _ in root.walk()]
    return sum(c for c in costs if c is not None), None not in costs


def slowest_path(root: Span) -> set[str]:
    """Follow the child that finished last, again and again: the chain that decided how long it all took."""
    path = {root.id}
    while root.children:
        root = max(root.children, key=lambda s: s.end if s.end is not None else s.start)
        path.add(root.id)
    return path


def money(value: float | None) -> str:
    return "?" if value is None else f"${value:.4f}"


def render_tree(roots: list[Span], prices: Prices) -> str:
    lines = []
    for root in roots:
        slow = slowest_path(root)
        for span, depth in root.walk():
            facts = [f"{span.seconds:.2f}s" if span.end is not None else "never finished"]
            if any(span.tokens):
                facts += [f"{span.tokens[0]:,} in, {span.tokens[1]:,} out", money(prices.cost(span))]
            name = f"{'* ' if span.id in slow else '  '}{'   ' * depth}{span.kind} {span.name}"
            lines.append(f"{name:<44}{'  '.join(facts)}")
            if span.error:
                lines.append(f"  {'   ' * depth}   ERROR {span.error}")
    return "\n".join(lines)


COLORS = {"agent": "#7c6cf0", "llm": "#0f9d7a", "tool": "#e08a1e", "step": "#7a8699"}
STYLE = """:root{color-scheme:light dark}body{font:15px/1.5 system-ui;margin:2rem auto;max-width:1100px;padding:0 1rem}
details{border-top:1px solid #8884}summary{display:grid;grid-template-columns:minmax(12rem,2fr) 3fr 11rem;gap:1rem;
padding:.4rem 0;cursor:pointer;align-items:center}.track{position:relative;height:12px;background:#8882;border-radius:6px}
.track i{position:absolute;height:100%;min-width:3px;border-radius:6px}
.num{text-align:right;font-variant-numeric:tabular-nums}
.bad{color:#d33}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#8881;padding:1rem;border-radius:8px}"""


def render_html(roots: list[Span], prices: Prices) -> str:
    """One page with a timeline. It has no scripts and loads nothing from the network."""
    spans = [(s, d) for root in roots for s, d in root.walk()]
    first = min((s.start for s, _ in spans), default=0)
    width = max(max((s.end or s.start for s, _ in spans), default=0) - first, 1e-9)
    rows = []
    for span, depth in spans:
        color = "#d33" if span.error else COLORS.get(span.kind, COLORS["step"])
        left, size = (span.start - first) / width * 100, span.seconds / width * 100
        facts = f"{span.seconds:.2f}s" + (f", {money(prices.cost(span))}" if any(span.tokens) else "")
        detail = json.dumps(span.data | ({"error": span.error} if span.error else {}), indent=2, ensure_ascii=False)
        rows.append(
            f'<details><summary><span style="padding-left:{depth * 1.2}rem" class="{"bad" if span.error else ""}">'
            f'{html.escape(span.name)} <small>{html.escape(span.kind)}</small></span><span class="track">'
            f'<i style="left:{left:.2f}%;width:{size:.2f}%;background:{color}"></i></span>'
            f'<span class="num">{facts}</span></summary><pre>{html.escape(detail)}</pre></details>')
    cost, known = total_cost(roots, prices)
    head = f"{len(spans)} spans, {width:.2f} seconds, {money(cost)}{'' if known else ' plus calls with no known price'}"
    return (f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>Trace</title><style>{STYLE}</style><h1>Trace</h1><p>{head}</p>{''.join(rows)}</html>")
