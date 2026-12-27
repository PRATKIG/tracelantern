from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import Prices, __version__, load, render_html, render_tree, totals
from .report import money, total_cost


def summary(roots, prices) -> dict:
    spans = [s for root in roots for s, _ in root.walk()]
    return {"seconds": sum(r.seconds for r in roots), "model calls": sum(s.kind == "llm" for s in spans),
            "tool calls": sum(s.kind == "tool" for s in spans), "errors": sum(bool(s.error) for s in spans),
            "tokens": sum(sum(s.tokens) for s in spans), "cost in $": total_cost(roots, prices)[0]}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tracelantern", description="Look at what an AI agent did.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="command")
    for name, text in {"show": "print the trace as a tree", "stats": "totals for every model and tool",
                       "html": "write a page with a timeline", "compare": "put two runs side by side"}.items():
        command = commands.add_parser(name, help=text)
        command.add_argument("trace")
        if name == "compare":
            command.add_argument("other")
        command.add_argument("--prices", metavar="FILE", help="JSON with your prices per million tokens")
        if name == "html":
            command.add_argument("-o", "--output", default="trace.html")
    args = parser.parse_args(argv)
    try:
        prices, roots = Prices.load(args.prices), load(args.trace)
        if args.command == "show":
            cost, known = total_cost(roots, prices)
            print(render_tree(roots, prices))
            print(f"\nTotal {money(cost)}" + ("" if known else " plus calls with no known price")
                  + ". The slowest path is marked with *")
        elif args.command == "stats":
            print(f"{'':<22}{'calls':>6}{'errors':>8}{'seconds':>9}{'in':>9}{'out':>8}{'cost':>10}")
            for (kind, name), g in sorted(totals(roots, prices).items(), key=lambda item: -item[1]["seconds"]):
                print(f"{kind + ' ' + name:<22}{g['calls']:>6}{g['errors']:>8}{g['seconds']:>9.2f}{g['input']:>9,}"
                      f"{g['output']:>8,}{money(g['cost']):>10}")
        elif args.command == "html":
            Path(args.output).write_text(render_html(roots, prices), encoding="utf-8")
            print(f"wrote {args.output}")
        else:
            one, two = summary(roots, prices), summary(load(args.other), prices)
            print(f"{'':<14}{'first':>10}{'second':>10}{'change':>10}")
            for key, a in one.items():
                b, digits = two[key], {"cost in $": 4, "seconds": 2}.get(key, 0)
                change = f"{(b - a) / a:+.0%}" if a else "-"
                print(f"{key:<14}{a:>10,.{digits}f}{b:>10,.{digits}f}{change:>10}")
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"tracelantern: {error}", file=sys.stderr)
        return 2
