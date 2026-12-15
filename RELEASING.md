# Publishing a Switchboard update

The Switchboard window checks this repository's **latest GitHub release**. When its tag is newer than the version it runs, it says so (a note in the corner, a card at the top of the page and a dot on **Updates** in the top bar), and **Update now** downloads that release's source code and runs the release's own installer (`windows/install.ps1` or `mac/install.sh`) on the install folder, without prompts, then reopens Switchboard. No built files need to be attached to the release.

Windows and Mac share one version number.

## Steps

1. Raise the version in both copies of `app/switchboard/__init__.py` (`windows/` and `mac/`), for example `__version__ = "1.6.0"`. The Mac installer reads it from there for `Switchboard.app`.
2. Commit and push to `main`.
3. On GitHub, open **Releases > Draft a new release**. Create the tag `v1.6.0` on `main`, give it a title, and write the notes. The notes appear under "What's new" in the update card, so keep them short and written for people using the app (plain text reads best; Markdown symbols are shown as typed).
4. Click **Publish release**. An open Switchboard window picks it up within a few hours, or right away with **Updates > Check now**.

Do not mark it as a pre-release or draft: Switchboard only reads the release GitHub calls "latest". Until the first release is published, GitHub answers "no release" and Switchboard simply says it is up to date.

## Notes

- Accounts, tokens and the Google bridge settings live in the credential store and Switchboard's data folder, not in the install folder, so updates never touch them. `.venv` is kept.
- The installer registers Switchboard with Claude again (same as a fresh install). Quit and reopen Claude after an update so it starts the new connector.
- Before installing, the updater copies `app/` (and on a Mac `Switchboard.app`) aside. If the installer fails, it puts them back and opens the old version again.
- `update.log` in the install folder (`D:\Applications\Tools\Switchboard`, `~/Applications/Switchboard`) records every failed check and every install step. `updates.json` holds the **Check for updates automatically** switch.
- Versions before 1.5.0 have no updater. Install 1.5.0 once by hand with the installer, as before.
