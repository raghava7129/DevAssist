from datetime import datetime
import hashlib
from pathlib import Path
import subprocess
from .tools import todos_prompt


LABELS = {"M": "modified", "D": "deleted", "A": "added", "??": "new"}


def git_handler(command):
    result = subprocess.run(
        f"git {command}", shell=True,
        capture_output=True, text=True
    )
    return result.stdout


def file_hash(path):
    file = Path(path)
    return (
        hashlib.md5(file.read_bytes()).hexdigest() if file.is_file() else None
    )


def git_state():
    state = {}
    for line in git_handler("status --porcelain").splitlines():
        path = line[3:]
        state[path] = (line[:2].strip(), file_hash(path))
    return state


LAST_STATE = git_state()


def todos_note():
    plan = todos_prompt()
    return f"\n<todos>\n{plan}\n</todos>" if plan else "" 


def file_changes():
    global LAST_STATE
    current_state = git_state()
    changed = {
        path: v[0] for path, v in current_state.items() if LAST_STATE.get(path) != v
    }
    LAST_STATE = current_state
    return changed


def file_changes_diff():
    changed = file_changes()
    if not changed:
        return ""
    lines = [
        f'{LABELS.get(code, code)}: {path}' for path, code in changed.items()
    ]
    return (
        "\n<system-remainder>\n"
        "These files changed since your last turn. Read them again before "
        "editing:\n" + "\n".join(lines) + "\n</system-reminder>"
    )


def state_msg():
    return {
        'role': 'user',
        'content': (
            '<env>\n'
            f"time: {datetime.now():%H:%M %d/%m/%Y}\n"
            f"git branch: {git_handler("branch --show-current").strip() or 'detached'}\n"
            "</env>" + todos_note() + file_changes_diff()
        )
    }

if __name__ == '__main__':
    print(git_handler("status --porcelain"))
