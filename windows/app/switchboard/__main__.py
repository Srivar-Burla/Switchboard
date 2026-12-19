import argparse
import sys

from . import __version__


def main(argv=None):
    p = argparse.ArgumentParser(prog="switchboard", description="One local connector for all your accounts.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd")
    sv = sub.add_parser("serve", help="Run the connector over stdio (your AI app starts this for you).")
    sv.add_argument("--profile", default=None, help="Which profile this app uses (default: everything).")
    sv.add_argument("--app", default=None, help="Name of the app, for the activity log.")
    a = sub.add_parser("accounts", help="Open the account page in your browser.")
    a.add_argument("--no-browser", action="store_true")
    a.add_argument("--port", type=int, default=0)
    sub.add_parser("app", help="Open Switchboard in its own window.")
    sub.add_parser("connect", help="Add Switchboard to the Claude desktop app and Claude Code.")
    sub.add_parser("list", help="Print connected accounts.")
    args = p.parse_args(argv)

    if args.cmd == "serve":
        import os
        if args.profile:
            os.environ["SWITCHBOARD_PROFILE"] = args.profile.strip().lower()
        if args.app:
            os.environ["SWITCHBOARD_APP"] = args.app.strip().lower()
        from .server import run
        run()
    elif args.cmd == "app":
        from .window import run
        run()
    elif args.cmd == "accounts" or args.cmd is None:
        from .manager import run
        run(open_browser=not getattr(args, "no_browser", False), port=getattr(args, "port", 0))
    elif args.cmd == "connect":
        # Used by the installer and updates: (re)connect, keeping the profile each app already has.
        from . import apps
        from . import claude_config as cc
        for path in cc.connect_desktop(apps._desktop_status()):
            print("Claude desktop app:", path)
        try:
            print("Claude Code:", cc.connect_code(apps._code_status()))
        except RuntimeError as e:
            print("Claude Code:", e)
        for app_id, prof in (("openwork", apps._opencode_status()), ("cursor", apps._cursor_status())):
            if prof:  # only apps already connected; paths may have moved
                try:
                    print(app_id + ":", apps.connect(app_id, prof))
                except Exception as e:
                    print(app_id + ":", e)
        for f in apps.code_folders():
            try:
                apps.connect("claude-code-folder", f["profile"], f["folder"])
            except Exception as e:
                print("Claude Code folder", f["folder"] + ":", e)
        print("Quit and reopen the Claude desktop app to load it.")
    elif args.cmd == "list":
        from . import store
        for acct in store.accounts():
            print(f"{store.SERVICE_NAMES[acct['service']]:<13} {acct['label']:<16} {acct['identity']}")


if __name__ == "__main__":
    sys.exit(main())
