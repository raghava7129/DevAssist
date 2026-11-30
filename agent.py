import sys
import shutil
import argparse
from .display import display
from . import session
from .llm import call_llm
from .config import SYSTEM_PROMPT
from . import compress
from .context import state_msg


def main():
    from .commands import cmd_handler
    from .tools import active_form, execute_tool_call

    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--resume', action='store_true', help='resume the last session'
    )
    parser.add_argument(
        '--show_full_response', action='store_true', help='show raw model response'
    )
    cli = parser.parse_args()

    display.banner(
        'linux' if sys.platform == 'linux' and shutil.which('bwrap') else ''
    )

    messages = [{'role': 'system', 'content': SYSTEM_PROMPT}]
    if cli.resume:
        saved_sessions = session.all_sessions()
        if saved_sessions:
            messages = session.open_session(saved_sessions[0]['id'])
            compress.strip(messages)
            display.resumed(messages)
            display.replay(messages)

    while True:
        user_input = display.ask()
        if not user_input:
            break

        if user_input.startswith('/'):
            msg = cmd_handler(user_input, messages)
            session.save(msg)
            continue

        messages.append({'role': 'user', 'content': user_input})

        while True:
            injection = state_msg()
            display.show_context(injection["content"], "#7aa2f7")

            if compress.remove_tool_output(messages):
                display.note("dropped old tool output to make this request fit")

            with display.loading(active_form()):
                message, usage = call_llm(messages + [injection])

            messages.append(message.model_dump(exclude_none=True))
            session.save(messages)
            display.usage(usage)

            if cli.show_full_response:
                display.full_response(message.model_dump(exclude_none=True))

            if message.content:
                display.agent(message.content)

            if not message.tool_calls:
                break

            for tool_call in message.tool_calls:
                args, result = execute_tool_call(tool_call)
                display.view_tool_activity(tool_call.function.name, args, result)

                messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": result,
                })
                session.save(messages)

        compress.sweep()
        compress.strip(messages)

    display.summary()

if __name__ == '__main__':
    main()



            