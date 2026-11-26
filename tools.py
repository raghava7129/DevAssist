import json
import os
import subprocess
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

from .skills import read_skill
from . import sandbox
from .subagent import subagent
from .permissions import check_permissions
from . import compress

ROOT_PATH = Path(os.getenv("ROOT_PATH", Path.cwd())).expanduser().resolve()
PACKAGE_NAME = Path(Path(__file__).parent.resolve().name)

TODOS = []
TASK_STATUS_MAPPING = {
    "pending": "[ ]",
    "in_progress": "[~]",
    "done": "[x]"
}


def _resolve_path(path: str) -> Path:
    try:
        expanded = Path(path).expanduser()
    except RuntimeError:
        expanded = Path(path)
    if expanded.is_absolute() and expanded.exists():
        return expanded.resolve()

    rel = Path(path.lstrip("~/"))
    n = len(PACKAGE_NAME.parts)

    if rel.parts[:n] == PACKAGE_NAME.parts:
        candidates = [ROOT_PATH / rel, ROOT_PATH / PACKAGE_NAME / rel]
    else: 
        candidates = [ROOT_PATH / PACKAGE_NAME / rel, ROOT_PATH / rel]

    for candidate in candidates:
        if candidate.exists():
            return candidate.resolve()

    return candidates[0].resolve()


def read_file(path: str) -> str:
    """Read a file and return its contents."""
    resolved_path = _resolve_path(path)
    try:
        with resolved_path.open("r", encoding="utf-8") as f:
            return compress.store_in_tempfile(f.read())
    except FileNotFoundError:
        return f"Error: File '{path}' not found under '{ROOT_PATH}'."

def write_file(path: str, content: str) -> None:
    """Create a file, or overwrite it if it already exists."""
    resolved_path = _resolve_path(path)
    with resolved_path.open("w", encoding="utf-8") as f:
        f.write(content)
    return f"Wrote to {resolved_path}"

def todos_prompt():
    return "\n".join(
        f"{TASK_STATUS_MAPPING[t['status']]} {t['content']}" for t in TODOS
    )

def write_todos(todos):
    """
    Record the plan for a multi-step task. Send the whole list everytime.
    Keep exactly one task in_progress and update it as you go.
    """

    active = [t for t in todos if t["status"] == "in_progress"]
    if len(active) > 1:
        return f"Error: {len(active)} tasks are in_progress. Only one task at a time is allowed."

    TODOS[:] = todos
    return todos_prompt() or "Todo list cleared."

def active_form():
    for todo in TODOS:
        if todo["status"] == "in_progress":
            return todo["activeForm"]
    return "thinking"

def bash(command):
    """Run a shell command and return its combined stdout and stderr."""
    try:
        result = sandbox.run(command)
    except subprocess.TimeoutExpired as expired:
        return (
            f"Timed out after {expired.timeout}s and was killed. "
            "Narrow it down - search inside the working directory rather than /."
        )
    return compress.store_in_tempfile((result.stdout + result.stderr) or "(no input)")


def execute_tool_call(tool_call):
    """
    Run tool calls through the permission layer.
    shared by both main loop and subagents. 
    """
    from .display import display
    name = tool_call.function.name

    try:
        args = json.loads(tool_call.function.arguments)
    except json.JSONDecodeError as e:
        return {}, f"Error: tool call args are not valid JSON ({e})."

    if name not in TOOLS:
        return args, f"Error: no tool named '{name}'. Available: {', '.join(TOOLS)}."

    try:
        action, reason = check_permissions(name, args)
        if action == 'deny':
            return args, f"Blocked by policy: {reason}"
        if action == "ask" and not display.approve(reason):
            return args, "The user denied this tool call."
        return args, TOOLS[name](**args)
    except TypeError as e:
        return args, f"Error: wrong arguments for {name} ({e})."
    except KeyError as e:
        return args, f"Error: {name} needs an argument you did not send: {e}."
    except Exception as e:
        return args, f"Error: {name} failed - {type(e).__name__}: {e}"


Tool_Schema = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": read_file.__doc__,
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "Path to the file to read",
                    }
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": write_file.__doc__,
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "File to write"},
                    "content": {"type": "string", "description": "The full contents"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_skill",
            "description": read_skill.__doc__,
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "description": "Name of the skill to open",
                    }
                },
                "required": ["name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_todos",
            "description": write_todos.__doc__,
            "parameters": {
                "type": "object",
                "properties": {
                    "todos": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "content": {
                                    "type": "string",
                                    "description": "The task, imperative: 'Fix the parser'",
                                },
                                "activeForm": {
                                    "type": "string",
                                    "description": "Present continuous: 'Fixing the parser'",
                                },
                                "status": {
                                    "type": "string",
                                    "enum": ["pending", "in_progress", "done"],
                                },
                            },
                            "required": ["content", "activeForm", "status"],
                        },
                    }
                },
                "required": ["todos"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "bash",
            "description": bash.__doc__,
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The shell command to run",
                    }
                },
                "required": ["command"]
            }
        },
    },
    {
        "type": "function",
        "function": {
            "name": "subagent",
            "description": subagent.__doc__,
            "parameters": {
                "type": "object",
                "properties": {
                    "description": {
                        "type": "string",
                        "description": (
                            "The question, written to stand alone: what to find "
                            "out, where to start looking, and what the answer "
                            "should contain."
                        ),
                    }
                },
                "required": ["description"],
            },
        },
    }
]


TOOLS = {
    "read_file": read_file,
    "write_file": write_file,
    "read_skill": read_skill,
    "write_todos": write_todos,
    "bash": bash,
    "subagent": subagent,
}


if __name__ == "__main__":
    from pathlib import Path
    # print(read_file("DevAssist/tools.py"))
    print('*** *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** ***')
    print(bash("ls"))
    print('*** *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** *** ***')
    print(Path.cwd().resolve())