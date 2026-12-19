# Switchboard

One local connector that gives Claude your work **and** personal accounts for GitHub, Google Drive, Gmail, Google Calendar and Notion, side by side. You manage accounts in Switchboard's own window, like any other desktop app. It runs on your own computer. The Claude desktop app and Claude Code start it for you, and it works the same whichever Claude account (work or personal) you're signed in to.

Tokens are kept in the operating system's credential store (Windows Credential Manager, or Keychain on a Mac). Nothing is sent anywhere except to GitHub, Google and Notion themselves.

## Download and set up

| | Folder | Set up once | Then open |
| --- | --- | --- | --- |
| Windows 10/11 | [`windows/`](windows/) | double-click `Install Switchboard.cmd` | **Switchboard** in the Start menu |
| macOS 11+ | [`mac/`](mac/) | run `bash install.sh` in Terminal | **Switchboard** in Applications, Spotlight or the Dock |

Both folders hold the same app (`app/`) with each system's installer. The Mac version is in daily use on macOS 26; the Windows installer is written to match it but hasn't been re-tested since the app got its own window.

## Install details

**Windows:** in `windows/`, double-click `Install Switchboard.cmd`. It installs to `D:\Applications\Tools\Switchboard` (pass another folder to `install.ps1 -Target` if you like). The window uses Edge WebView2, which comes with Windows 10 and 11.

**Mac:** in `mac/`, run `bash install.sh` in Terminal. It installs to `~/Applications/Switchboard` and makes **Switchboard.app** in Applications, so it's in Launchpad and Spotlight and can go in the Dock. Building the app needs Apple's command line tools (`xcode-select --install`).

Both need Python 3.10 or newer (`winget install Python.Python.3.12` on Windows, `brew install python@3.12` on a Mac). The installer:

1. copies the app and makes a private Python environment for it,
2. adds a **Switchboard** app (Start menu and Desktop shortcuts on Windows, Switchboard.app on a Mac),
3. adds Switchboard to the Claude desktop app and to Claude Code,
4. opens Switchboard.

Then quit the Claude desktop app fully (tray icon, Quit) and open it again.

## Add accounts

Open **Switchboard**. Give each account a short name, like `work` or `personal`. Claude uses these names.

**GitHub:** for each GitHub account, sign in to it on github.com and make a classic personal access token with `repo`, `read:org` and `notifications` (the page links straight to the form with these ticked). If a work organization uses SSO, choose Configure SSO next to the token and authorize it. Paste the token on the page.

**Google Drive:** once, make a sign-in client of your own (about 5 minutes; the page shows these steps with links):

1. In Google Cloud, with your personal Google account, create a project called Switchboard.
2. Turn on the Google Drive API.
3. In Google Auth Platform, choose Get started, name the app Switchboard, pick External, finish. Under Audience, choose Publish app. (In Testing mode Google signs you out every 7 days.)
4. Under Clients, create a Desktop app client and download its JSON. Paste it on the page.

Then choose **Sign in with Google** once per Google account. The sign-in opens in your browser (Google doesn't allow it inside app windows) and Switchboard picks it up by itself. Google will warn that it hasn't verified the app; that's expected, because the app is yours. Choose Advanced, then Go to Switchboard. Switchboard can read and write Drive.

**No Google Cloud project?** Use the **Google bridge** (Drive, Gmail and Calendar) on the Google tab instead. For each Google account, Switchboard writes a short Apps Script for you to paste at script.google.com, run once, and deploy as a web app. It hands Switchboard a short-lived Google key when asked with a secret kept on your computer. A Workspace admin can block Apps Script or web apps open to Anyone.

**Notion:** for each workspace, create an internal integration at notion.so/profile/integrations with read content access, and copy its secret. In Notion, add the integration to each top-level page Claude should see (... then Connections).

## What Claude can do

GitHub and Notion are read-only. Google Drive can also be written to, Gmail (same Google accounts) can read, label, draft and send, and Google Calendar can read, add, change and delete events and answer invitations.

| Tool | What it does |
| --- | --- |
| `list_accounts` | Shows every account and its name |
| `github_search` | Searches issues and PRs, repositories or code, across all GitHub accounts or one |
| `github_list_repos` | Recently updated repositories per account |
| `github_get_file` | Reads a file or lists a folder |
| `github_get_issue` | Reads an issue or PR with its comments |
| `github_api_get` | Any read-only GitHub API call |
| `drive_search`, `drive_recent` | Searches or lists recent files, across all Google accounts or one |
| `drive_list_folder` | Lists a folder |
| `drive_read_file` | Reads a Doc (as Markdown), Sheet (CSV), Slides, PDF or text file |
| `drive_create_file` | Creates a Doc (from Markdown), Sheet (from CSV), folder or plain file |
| `drive_upload_file` | Uploads a file from this computer, optionally converting it to a Doc, Sheet or Slides |
| `drive_update_file` | Replaces a file's content (Drive keeps earlier versions) |
| `drive_rename_move` | Renames a file or moves it to another folder |
| `drive_trash_file` | Moves a file to Drive's trash |
| `gmail_search`, `gmail_read_thread`, `gmail_list_labels` | Searches and reads mail across Google accounts |
| `gmail_modify_thread` | Archives, marks read, stars or labels a thread |
| `gmail_create_draft`, `gmail_send_draft` | Saves a draft (or reply); sends it only after you say so |
| `calendar_list_calendars`, `calendar_events`, `calendar_get_event` | Lists calendars and events across Google accounts |
| `calendar_create_event`, `calendar_update_event`, `calendar_delete_event` | Adds, changes or deletes events; guests are only emailed when you say so |
| `calendar_respond` | Answers an invitation yes, no or maybe |
| `notion_search` | Searches pages and databases across workspaces |
| `notion_read_page` | Reads a page as text, or a database's rows |

Search tools look in every account unless you name one, and label each result with the account it came from. Ask things like "find my open PRs in both GitHub accounts" or "search my work Drive for the Q3 plan".

## Profiles: what each AI app may reach

Each AI app on your computer can get its own **profile**. In a profile, every account is **Off** (that app can't see it at all), **Read**, or **Write**. **Can send** is a separate switch for anything that reaches other people: sending mail, emailing calendar guests and answering invitations. Accounts added later get the profile's "accounts added later" level. The built-in **Everything** profile gives full access, as before.

Under **Apps** in the window, pick a profile for the Claude desktop app, Claude Code, OpenWork / OpenCode or Cursor and choose Connect. Claude Code can also use a different profile in one folder (for example, work repos on a work-only profile); that folder setting wins over its every-folder one. Changes to a profile apply on the app's next request, without a restart. **Activity** lists every request each app made, including ones its profile refused.

A profile keeps an AI to the accounts you gave it. It isn't a lock against other programs running as you on the same computer, which could start Switchboard with another profile.

## Good to know

- **Only on this computer.** Claude on the web and on your phone can't reach local connectors.
- **Work Claude account.** If your company manages Claude, an admin setting can turn off local connectors in the desktop app. If Switchboard doesn't show up under the work account, that's the likely reason.
- **Work Google account.** A Google Workspace admin can block sign-in to apps they haven't approved. If the work sign-in is refused, ask IT to allow it, or use a token-based service instead.
- **Tokens expire.** When one does, Claude will say so. Add the account again under the same name.
- Command line: `sb.py list` prints accounts, `sb.py connect` reconnects every app with the profile it already has, `sb.py app` opens the window, and `sb.py accounts` opens the same page in a browser instead.

## Updates

Switchboard updates itself from this repository's GitHub Releases. While its window is open it looks shortly after opening and then every few hours, tells you when a new version is out, and **Update now** reinstalls Switchboard in place and reopens it. Turn the automatic check off, or check right away, under **Updates** in the top bar. Publishing a release is described in [RELEASING.md](RELEASING.md).

## Remove it

Remove each account on the page (this deletes its token from the credential store). Then delete `switchboard` from `mcpServers` in the Claude desktop config (Settings, Developer, Edit Config), run `claude mcp remove --scope user switchboard`, and delete the install folder and shortcuts.

## Licence

MIT. See [LICENSE](LICENSE).
