import argparse
import sys

from . import __version__


def main(argv=None):
    p = argparse.ArgumentParser(prog="switchboard", description="One local connector for all your accounts.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="Run the connector over stdio (Claude starts this for you).")
    a = sub.add_parser("accounts", help="Open the account page in your browser.")
    a.add_argument("--no-browser", action="store_true")
    a.add_argument("--port", type=int, default=0)
    sub.add_parser("app", help="Open Switchboard in its own window.")
    sub.add_parser("connect", help="Add Switchboard to the Claude desktop app and Claude Code.")
    sub.add_parser("list", help="Print connected accounts.")
    args = p.parse_args(argv)

    if args.cmd == "serve":
        from .server import run
        run()
    elif args.cmd == "app":
        from .window import run
        run()
    elif args.cmd == "accounts" or args.cmd is None:
        from .manager import run
        run(open_browser=not getattr(args, "no_browser", False), port=getattr(args, "port", 0))
    elif args.cmd == "connect":
        from . import claude_config as cc
        for path in cc.connect_desktop():
            print("Claude desktop app:", path)
        try:
            print("Claude Code:", cc.connect_code())
        except RuntimeError as e:
            print("Claude Code:", e)
        print("Quit and reopen the Claude desktop app to load it.")
    elif args.cmd == "list":
        from . import store
        for acct in store.accounts():
            print(f"{store.SERVICE_NAMES[acct['service']]:<13} {acct['label']:<16} {acct['identity']}")


if __name__ == "__main__":
    sys.exit(main())
