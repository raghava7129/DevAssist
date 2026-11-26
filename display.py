import json

from unittest.mock import patch

from pathlib import Path

from contextlib import contextmanager

from prompt_toolkit import PromptSession
from prompt_toolkit.formatted_text import HTML
from prompt_toolkit.history import FileHistory
from prompt_toolkit.styles import Style

from rich.console import Console, Group
from rich.json import JSON
from rich.padding import Padding
from rich.panel import Panel
from rich.rule import Rule
from rich.table import Table
from rich.text import Text
from rich.markdown import Markdown


HISTORY = Path.home() / ".agents" / "history"

STYLE = Style.from_dict({"prompt": "bold #f34b25"})

TOOL = "#5ade8a"
MUTED = "#565f89"
ACCENT = "#7aa2f7"
USER = "#9ece6a"

MAX_TOOL_OUTPUT_LINES = 12


class Display():
    def __init__(self):
        self.console = Console()
        self.SESSION = None
        self.agg_stats = {}

    def clear(self):
        self.console.clear()

    def read(self, prompt='> '):
        self.SESSION
        if self.SESSION is None:
            HISTORY.parent.mkdir(parents=True, exist_ok=True)
            self.SESSION = PromptSession(
                history=FileHistory(str(HISTORY)),
                style=STYLE,
            )
        return self.SESSION.prompt(HTML(f"<prompt>{prompt}</prompt>"))

    def ask(self):
        self.console.print()
        try:
            return self.read().strip()
        except (EOFError, KeyboardInterrupt):
            self.console.print()
            return ""

    def approve(self, reason):
        self.console.print(Padding(Text(reason, style=f"bold {TOOL}"), (1, 0, 0, 2)))
        try:
            answer = self.read("  allow? (y/n)> ").strip()
        except (EOFError, KeyboardInterrupt):
            return False
        return answer.lower().startswith("y")

    def show_context(self, context, style, title=None):
        self.console.print(
            Padding(
                Panel(
                    Text(context.strip(), style=MUTED),
                    title=Text(title, style=style) if title else None,
                    title_align="left",
                    border_style=style,
                    padding=(0, 1),
                ),
                (1, 2, 0, 4),
            )
        )

    def full_response(self, data):
        self.console.print(
            Padding(
                Panel(
                    JSON.from_data(data),
                    title=Text("raw response", style=f"italic {MUTED}"),
                    title_align="left",
                    border_style=TOOL,
                    padding=(0, 1),
                ),
                (1, 2, 0, 2),
            )
        )

    def summary(self):
        if not self.agg_stats:
            return

        table = Table.grid(padding=(0, 2))
        table.add_column(style=MUTED)
        table.add_column(style=f"bold {ACCENT}", justify="right")
        for key, value in self.agg_stats.items():
            table.add_row(key.replace("_", " "), f"{value:,}")

        self.console.print(Padding(table, (1, 2)))
        self.console.print(Rule(style=MUTED))
        self.console.print()

    @contextmanager
    def loading(self, label='working...'):
        with self.console.status(
            Text(label, style=MUTED), spinner="dots", spinner_style=ACCENT
        ):
            yield

    def usage(self, stats):
        for key, value in stats.items():
            self.agg_stats[key] = self.agg_stats.get(key, 0) + (value or 0)

        parts = " · ".join(
            f"{value:,} {key.replace('_tokens', '')}"
            for key, value in stats.items()
            if value
        )
        self.console.print(Padding(Text(parts, style=MUTED), (1, 0, 0, 2)))

    def user(self, text):
        self.console.print(
            Padding(
                Text(text.strip(), style=f"bold {USER}"),
                (1, 0, 0, 2)
            )
        )

    def agent(self, text):
        self.console.print(
            Padding(
                Group(
                    Text("agent", style=f"bold {ACCENT}"),
                    Padding(Markdown(text.strip()), (1, 0, 0, 0)),
                ),
                (1, 2, 0, 2),
            )
        )

    def view_tool_activity(self, name, args, result, nested=False):
        header = Text.assemble(
            (f'{name}   ', f'bold {TOOL}'),
            (self._format_args(args), MUTED)
        )
        self.console.print(
            Padding(
                Panel(
                    Group(
                        header, Rule(style=MUTED), self._format_result(result)
                    ),
                    border_style=MUTED,
                    padding=(0, 1),
                ),
                (1, 2, 0, 6 if nested else 2),
            )
        )

    def _format_args(self, args):
        if len(args) == 1:
            return str(next(iter(args.values())))
        return json.dumps(args)

    def _format_result(self, result):
        lines = result.strip().splitlines() or ["(no output)"]
        shown = lines[:MAX_TOOL_OUTPUT_LINES]
        body = Text("\n".join(shown), style=MUTED)
        hidden = len(lines) - len(shown)
        if hidden > 0:
            body.append(f"\n… {hidden} more lines", style=f"italic {TOOL}")
        return body

    def banner(self, sandbox_name='None'):
        self.console.print()
        self.console.print(
            Rule(Text(" coding agent ", style=f"bold {ACCENT}"), style=MUTED)
        )
        self.console.print(
            Padding(
                Text(
                    f"sandbox: {sandbox_name}  ·  enter for a newline  ·  ctrl-d to exit",
                    style=MUTED
                ),
                (0, 0, 0, 2)
            )
        )

    def resumed(self, messages, label="resumed"):
        turns = sum(1 for m in messages if m["role"] == "user")
        self.console.print(
            Padding(
                Text(
                    f"{label} · {len(messages)} messages · {turns} turns",
                    style=MUTED
                ),
                (0, 0, 0, 2),
            )
        )

    def replay(self, messages):
        results = {
            m["tool_call_id"]: m["content"] for m in messages if m["role"] == "tool"
        }
        for message in messages:
            if message["role"] == "user":
                self.user(message["content"])
            elif message["role"] == "assistant":
                if message.get("content"):
                    self.agent(message["content"])
                for call in message.get("tool_calls") or []:
                    self.view_tool_activity(
                        call["function"]["name"],
                        json.loads(call["function"]["arguments"]),
                        results.get(call["id"], ""),
                    )

    def note(self, text):
        self.console.print(
            Padding(
                Text(text, style=MUTED),
                (1, 0, 0, 2)
            )
        )

    def pick_idx(self, title, rows):
        self.console.print(
            Padding(
                Text(title, style=f'bold {ACCENT}')
            )
        )
        for i, row in enumerate(rows):
            self.console.print(
                Padding(
                    Text(f"{i:>3}   {row}", style=MUTED),
                    (0, 0, 0, 2)
                )
            )
        try:
            row_num = self.read('\n Enter row number to pick>   ').strip()
        except (EOFError, KeyboardInterrupt):
            return None
        return (
            int(row_num) if row_num.isdigit() and int(row_num) < len(rows)
            else None
        )

display = Display()


if __name__ == "__main__":
    from .test_msg import messages

    display.banner('linux')
    display.resumed(messages, label="demo")

    display.replay(messages)

    with patch.object(display, 'read', return_value='1'):
        print(display.pick_idx("pick a row", ["row 1", "row 2", "row 3"]))