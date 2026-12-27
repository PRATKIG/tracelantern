import asyncio
import contextlib
import io
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from tracelantern import Prices, Tracer, load, render_html, render_tree, totals
from tracelantern.cli import main

EXAMPLES = Path(__file__).parent.parent / "examples"


class Recording(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path, self.now = Path(folder.name, "t.jsonl"), 100.0
        self.trace = Tracer(self.path, clock=lambda: self.now)

    def test_nesting_time_and_errors(self):
        with contextlib.suppress(KeyError), self.trace.span("agent", "agent"):
            self.now += 1
            with self.trace.span("inner") as inner:
                inner.set(note="hi")
                self.now += 2
            raise KeyError("x")
        root, = load(self.path)
        self.assertEqual((root.name, root.seconds, root.error), ("agent", 3, "KeyError: 'x'"))
        self.assertEqual((root.children[0].seconds, root.children[0].data), (2, {"note": "hi"}))

    def test_async_tasks_keep_their_own_parent(self):
        async def job(name):
            with self.trace.span(name):
                await asyncio.sleep(0)
                with self.trace.span(f"{name} child"):
                    await asyncio.sleep(0)

        async def everything():
            with self.trace.span("root"):
                await asyncio.gather(*(job(str(i)) for i in range(5)))

        asyncio.run(everything())
        root, = load(self.path)
        self.assertEqual([[c.name for c in s.children] for s in root.children], [[f"{i} child"] for i in range(5)])

    def test_threads(self):
        with self.trace.span("root"), ThreadPoolExecutor(4) as pool:
            list(pool.map(self.trace.carry(lambda i: self.trace.span(str(i)).__enter__()), range(20)))
        self.assertEqual(len(load(self.path)[0].children), 20)

    def test_secrets_are_hidden_and_long_text_is_cut(self):
        @self.trace.wrap()
        def fetch(url, headers=None):
            return "x" * 5000

        fetch("u", headers={"Authorization": "Bearer abc"})
        with self.trace.span("s", config={"db": {"PASSWORD": "abc"}}, max_tokens=5):
            pass
        text = self.path.read_text()
        self.assertNotIn("abc", text)
        self.assertLess(len(text), 4000)
        self.assertEqual(load(self.path)[1].data["max_tokens"], 5)

    def test_a_crash_leaves_a_readable_trace(self):
        lost = self.trace.span("lost")
        lost.__enter__()
        with self.path.open("a") as file:
            file.write('{"event": "end", "id"')
        root, = load(self.path)
        self.assertIsNone(root.end)
        self.assertIn("never finished", render_tree([root], Prices()))
        self.path.write_text("junk\n{}\n")
        with self.assertRaisesRegex(ValueError, "line 1"):
            load(self.path)


class Reports(unittest.TestCase):
    def test_unknown_price_is_not_free(self):
        roots = load(EXAMPLES / "before.jsonl")
        known = Prices.load(EXAMPLES / "prices.json")
        groups = totals(roots, known)
        self.assertAlmostEqual(groups["llm", "large-model"]["cost"], (9000 * 3 + 240 * 15) / 1e6)
        self.assertEqual(groups["tool", "search"]["errors"], 1)
        self.assertIsNone(totals(roots, Prices())["llm", "large-model"]["cost"])

    def test_html_is_safe(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "t")
            with Tracer(path).span("<script>alert(1)</script>", "x", note="</pre><img src=x>"):
                pass
            page = render_html(load(path), Prices())
        self.assertNotIn("<script", page)
        self.assertNotIn("<img", page)

    def test_command_line(self):
        def cli(*args):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = main([str(a) for a in args])
            return code, out.getvalue()

        before, prices = EXAMPLES / "before.jsonl", ("--prices", EXAMPLES / "prices.json")
        self.assertIn("ERROR TimeoutError", cli("show", before, *prices)[1])
        self.assertIn("plus calls with no known price", cli("show", before)[1])
        self.assertIn("search", cli("stats", before, *prices)[1])
        self.assertIn("-62%", cli("compare", before, EXAMPLES / "after.jsonl", *prices)[1])
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(cli("html", before, "-o", Path(folder, "x.html"))[0], 0)
        self.assertEqual(cli("show", "missing")[0], 2)
        self.assertNotIn("sk-123", json.dumps(before.read_text()))


if __name__ == "__main__":
    unittest.main()
