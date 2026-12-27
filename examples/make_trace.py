"""Record a pretend agent run. The clock is simulated, so the result is always the same."""

import sys
from pathlib import Path

from tracelantern import Tracer

now = [1_767_225_600.0]


def record(path, prompt_tokens, retry):
    Path(path).unlink(missing_ok=True)
    trace = Tracer(path, clock=lambda: now[0])

    def model(name, tokens_in, tokens_out, seconds):
        with trace.span("chat", "llm", model=name) as span:
            now[0] += seconds
            span.set(input_tokens=tokens_in, output_tokens=tokens_out)

    with trace.span("answer question", "agent", question="Which kettle is cheapest?"):
        model("small-model", prompt_tokens, 60, 0.8)
        if retry:
            try:
                with trace.span("search", "tool", query="kettel", api_key="sk-123"):
                    now[0] += 2.5
                    raise TimeoutError("no answer after 2.5 seconds")
            except TimeoutError:
                pass
        with trace.span("search", "tool", query="kettle") as span:
            now[0] += 0.4
            span.set(result=["K-100", "K-200"])
        model("large-model", prompt_tokens * 3, 240, 3.1)


record(Path(sys.argv[1], "before.jsonl"), 3000, retry=True)
record(Path(sys.argv[1], "after.jsonl"), 900, retry=False)
