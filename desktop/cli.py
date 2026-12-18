"""AstraDesk Agent command line. Author: Aryanmouli Cherupalli.

Usage:
  python cli.py "briefing"
  python cli.py --speak "briefing"
  python cli.py --listen
  python cli.py            (interactive session, type quit to leave)
"""

import sys

from agent import APP_NAME, AstraDesk, listen, speak


def run_once(agent: AstraDesk, command: str, use_voice: bool = False) -> str:
    result = agent.handle(command)
    line = f"[{result['mode']}] tool={result['tool']} verified={result['verified']}"
    output = f"{line}\n{result['reply']}"
    if use_voice:
        voice = speak(result["reply"])
        output += f"\nVoice: {voice}"
    return output


def main(argv: list[str]) -> int:
    agent = AstraDesk()
    args = [a for a in argv if a not in {"--speak", "--listen"}]
    use_voice = "--speak" in argv
    if "--listen" in argv:
        heard = listen()
        if not heard["heard"]:
            print(heard["fallback"])
            return 0
        print(f"Heard: {heard['heard']}")
        print(run_once(agent, heard["heard"], use_voice))
        return 0
    if args:
        print(run_once(agent, " ".join(args), use_voice))
        return 0
    print(f"{APP_NAME} ({agent.mode}). Plain words work. Type help, or quit to leave.")
    while True:
        try:
            command = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if command.lower() in {"quit", "exit"}:
            return 0
        if command:
            print(run_once(agent, command, use_voice))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
