# Switchboard for Windows

1. Install Python 3.10 or newer: `winget install Python.Python.3.12` (or python.org, ticking "Add python.exe to PATH").
2. Double-click `Install Switchboard.cmd`.

It installs to `D:\Applications\Tools\Switchboard` (run `install.ps1 -Target <folder>` for another place), adds **Switchboard** to the Start menu and Desktop, adds it to the Claude desktop app and Claude Code, and opens it. The window uses Edge WebView2, which comes with Windows 10 and 11. Quit Claude from the tray icon and reopen it to load the connector.

See the main [README](../README.md) for adding accounts.
