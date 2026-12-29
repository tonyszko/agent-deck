import argparse
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

HOME = Path(os.environ.get("AGENTDECK_HOME", Path.home() / ".agentdeck"))


def main():
    parser = argparse.ArgumentParser(prog="agentdeck")
    commands = parser.add_subparsers(dest="cmd")
    serve = commands.add_parser("serve")
    serve.add_argument("--virtual", action="store_true")
    commands.add_parser("devices")
    commands.add_parser("agentdeck-claude-usage")
    commands.add_parser("agentdeck-antigravity-usage")
    commands.add_parser("refresh-antigravity")
    for action in ("pair", "unpair"):
        commands.add_parser(action).add_argument("device")
    for action in ("install-hooks", "uninstall-hooks", "hook"):
        cmd = commands.add_parser(action)
        cmd.add_argument("agent", choices=["codex", "claude", "antigravity"])
    status = commands.add_parser("status")
    status.add_argument("agent")
    status.add_argument(
        "status",
        choices=[
            "idle",
            "working",
            "approval",
            "input",
            "review",
            "error",
            "unknown",
            "offline",
        ],
    )
    status.add_argument("--task")
    status.add_argument("--session", default="default")
    status.add_argument("--pid", type=int)
    status.add_argument("--url")
    args = parser.parse_args()
    if args.cmd == "refresh-antigravity":
        from agentdeck.antigravity import refresh

        try:
            print(refresh())
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
    elif args.cmd in ("agentdeck-claude-usage", "agentdeck-antigravity-usage"):
        from agentdeck.hooks import receive

        receive(args.cmd.split("-")[1], usage=True)
    elif args.cmd in ("devices", "pair", "unpair"):
        import subprocess

        from agentdeck.mesh import configure

        try:
            configure(HOME, args.cmd, getattr(args, "device", None))
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            parser.error(str(exc))
    elif args.cmd in ("install-hooks", "uninstall-hooks", "hook"):
        from agentdeck import hooks

        if args.cmd == "hook":
            hooks.receive(args.agent)
        else:
            print(hooks.install(args.agent, uninstall=args.cmd == "uninstall-hooks"))
    elif args.cmd == "status":
        try:
            token = (HOME / "token").read_text().strip()
            data = {
                "id": args.session,
                "agent": args.agent,
                "status": args.status,
                "title": args.task or args.agent,
                "pid": args.pid,
                "url": args.url,
            }
            request = Request(
                "http://127.0.0.1:8765/api/events",
                json.dumps(data).encode(),
                headers={
                    "Authorization": "Bearer " + token,
                    "Content-Type": "application/json",
                },
            )
            with urlopen(request, timeout=3) as response:
                print(response.read().decode())
        except OSError as exc:
            parser.error(str(exc))
    else:
        import uvicorn

        from agentdeck.server import create_app

        uvicorn.run(
            create_app(HOME, not getattr(args, "virtual", False)),
            host="127.0.0.1",
            port=8765,
            access_log=False,
        )


if __name__ == "__main__":
    main()
