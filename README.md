<p align="center"><img src="assets/logo.svg" width="88" alt="Tracelantern logo"></p>
<h1 align="center">Tracelantern</h1>
<p align="center"><b>Shows what an AI agent did, how long it took and what it cost</b></p>
<p align="center">
  <a href="https://github.com/PRATKIG/tracelantern/actions/workflows/tests.yml"><img src="https://github.com/PRATKIG/tracelantern/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
</p>

**Tracelantern is a free, open-source tracer for AI agents.** It records every model call and tool call to a plain file on your computer and shows them as a tree, a timeline or a comparison. No server, no account, and no data leaves your machine.

## Quick answers

| Question | Answer |
|---|---|
| **What is Tracelantern?** | A free command-line tool and library that shows what an AI agent did, how long it took and what it cost |
| **Who is it for?** | Developers who want to know why an agent was slow, expensive or wrong |
| **What do I give it?** | Python code with a few `with trace.span(...)` lines |
| **What do I get?** | A tree in the terminal, an HTML timeline, totals per model, and a comparison of two runs |
| **What does it need?** | Python 3.10 or newer, nothing else |
| **Does it cost anything?** | No. It is open source under the MIT license |

**Jump to:** [Why it exists](#why-it-exists) · [Install](#install) · [Examples](#examples) · [How it works](#how-it-works) · [Limits](#limits) · [FAQ](#faq)

## Why it exists

When an agent gives a bad answer, the answer itself tells you little. You need to see the path: which tool failed, how often it tried again, and where the tokens went.

Observability platforms do this well for teams in production. During development you often just want to look at the last run. A file you can open, search and delete is enough for that.

## Install

```bash
pip install git+https://github.com/PRATKIG/tracelantern
```

It needs Python 3.10 or newer and has no dependencies.

## Examples

The files used here are in the [`examples`](examples) folder.

### See what happened

The run is simulated, and the prices come from a file with made-up numbers.

```console
$ tracelantern show examples/before.jsonl --prices examples/prices.json
* agent answer question                     6.80s
     llm chat                               0.80s  3,000 in, 60 out  $0.0016
     tool search                            2.50s
        ERROR TimeoutError: no answer after 2.5 seconds
     tool search                            0.40s
*    llm chat                               3.10s  9,000 in, 240 out  $0.0306

Total $0.0322. The slowest path is marked with *
```

### Compare two versions

Did the change help? The second run no longer has the failing search, and its prompt is shorter.

```console
$ tracelantern compare examples/before.jsonl examples/after.jsonl --prices examples/prices.json
                   first    second    change
seconds             6.80      4.30      -37%
model calls            2         2       +0%
tool calls             2         1      -50%
errors                 1         0     -100%
tokens            12,300     3,900      -68%
cost in $         0.0322    0.0123      -62%
```

### Find the expensive part

```console
$ tracelantern stats examples/after.jsonl --prices examples/prices.json
                       calls  errors  seconds       in     out      cost
agent answer question      1       0     4.30        0       0   $0.0000
llm large-model            1       0     3.10    2,700     240   $0.0117
llm small-model            1       0     0.80      900      60   $0.0006
tool search                1       0     0.40        0       0   $0.0000
```

### Record your own agent

Spans nest by themselves. Fields that look like secrets are hidden before they reach the file.

```python
from tracelantern import Prices, Tracer, load, render_tree

clock = iter(range(100)).__next__  # a pretend clock, so this example always prints the same
trace = Tracer("run.jsonl", clock=clock)
with trace.span("answer", "agent"):
    with trace.span("search", "tool", query="kettle", api_key="sk-123"):
        pass
    with trace.span("chat", "llm", model="small") as span:
        span.set(input_tokens=900, output_tokens=60)
print(render_tree(load("run.jsonl"), Prices()))
```

Prints:

```text
* agent answer                              5.00s
     tool search                            1.00s
*    llm chat                               1.00s  900 in, 60 out  ?
```

## How it works

- Each span is written to the file as it happens, so a crashed run is still readable.
- Nesting follows Python's context variables, which also works with async code.
- Fields named like passwords or keys are replaced before they are written.
- The HTML page is one file that loads nothing from elsewhere, so you can send it to a colleague.

## Limits

- You add the spans yourself. It does not patch any library.
- Prices are not built in, because they change. Without a price file the cost is left out.
- Secrets are found by the name of the field. A key inside normal text stays, so use [Leakstop](https://github.com/PRATKIG/leakstop) for that.

## FAQ

### What is LLM tracing?

Recording each model and tool call of a run with its time, tokens and result, so you can see how an answer came about.

### Does it send my prompts anywhere?

No. Everything is written to a file on your computer.

### What is a span?

One piece of work with a start and an end, such as a model call. Spans can contain others, which makes the tree.

### How do I trace existing functions?

Put `@trace.wrap("tool")` above them.

### Does it work with threads and async code?

Async works by itself. For threads, wrap the function with `trace.carry` so that its spans land in the right place.

### How do I add prices?

Pass a JSON file with the price per million tokens for each model you use.

## Related work

[Langfuse](https://github.com/langfuse/langfuse) is an open-source platform for teams, with a server and dashboards. Tracelantern is a file and a command.

## More free tools

- [Pacebench](https://github.com/PRATKIG/pacebench) measures how fast a language model server is under load
- [Loopwright](https://github.com/PRATKIG/loopwright) runs an AI agent loop that knows when to stop
- [Leakstop](https://github.com/PRATKIG/leakstop) hides secrets and personal data from language models

Found a bug or missing something? [Open an issue](https://github.com/PRATKIG/tracelantern/issues).

## About the author

Hi, I'm Prateek. I founded [SettleBuddy](https://settlebuddy.io), one AI app for your whole move to a new country. It covers visas, housing, learning the language and settling in.

Made by **Prateek Singh** ([Instagram](https://www.instagram.com/yours_trulyprateek/)), founder of **SettleBuddy** ([settlebuddy.io](https://settlebuddy.io))
