# Switchboard for Mac

1. Install Python 3.10 or newer (python.org, or `brew install python@3.12`) and Apple's command line tools (`xcode-select --install`).
2. In Terminal, `cd` into this folder and run `bash install.sh`.

It installs to `~/Applications/Switchboard`, makes **Switchboard.app** in Applications (Launchpad, Spotlight, Dock), adds Switchboard to the Claude desktop app and Claude Code, and opens it. Quit Claude (Cmd+Q) and reopen it to load the connector.

`launcher.c` is the app's tiny native launcher: macOS 26 won't open an app whose executable is a script. See the main [README](../README.md) for adding accounts.
