# Switchboard: Product Context

## Origin

I keep two of everything: a work GitHub and a personal one, a work Google account and a personal one, more than one Notion workspace. When I ask Claude something like "find my open PRs", the honest answer usually spans both. A hosted connector signs in to one account per service, and it belongs to whichever Claude account I happen to be using, so the other half of my work was always out of reach or needed a second conversation.

Switchboard is one local connector that holds all of those accounts at once and gives each a short name (`work`, `personal`), so Claude can search across them or act on one of them by name.

## The user and the job

The user is one person with several accounts per service who uses the Claude desktop app or Claude Code on their own computer. The job is: "let Claude see and act on all my accounts in one conversation, without me copying things between them, and without handing my tokens to another server."

That framing ruled out a hosted service early. Tokens for a work GitHub or a work Gmail are not something I want sitting on someone else's machine, and a local connector is what the Claude desktop app and Claude Code already know how to start.

## Product decisions and tradeoffs

**Local stdio MCP server, registered in both Claude apps.** The installer writes Switchboard into the Claude desktop config and runs `claude mcp add` for Claude Code. Both read their local connector list from the computer's user profile, not from the Claude account, so whichever Claude account is signed in sees the same accounts. The cost is reach: Claude on the web and on a phone cannot use a local connector, and a company that manages Claude can switch local connectors off. The README says both plainly.

**Every tool takes an account label, and search defaults to all accounts.** Search results carry the label they came from, and tools that read or change a single item need the label. This keeps the model from guessing which account an item lives in and makes cross-account questions one call.

**Secrets in the operating system's credential store.** Tokens and the Google client secret live in Windows Credential Manager or the macOS Keychain through `keyring`. The account list itself (service, label, who it signs in as) is a small JSON file with no secrets in it. Nothing is sent anywhere except GitHub, Google and Notion.

**Read-only where possible, explicit consent where not.** GitHub and Notion are read-only. Drive can create, upload, replace, rename, move and trash. Gmail can label, draft and send, but the server instructions tell Claude to show the draft and get a yes before `gmail_send_draft`. Calendar can create, change and delete events and answer invitations, and anything that emails other people (guests, invite replies, deleting a meeting with guests) needs the person's yes first. Tools carry read-only and destructive hints so the Claude apps can ask for approval where it matters.

**Two ways into Google.** The standard path is a Google Cloud project with a Desktop OAuth client the user creates themselves (about five minutes, published out of Testing mode so Google does not sign them out every seven days). That is real friction for a personal tool, so there is also a Google bridge: Switchboard writes a short Apps Script for each Google account, the user pastes it at script.google.com, runs it once to grant Drive, Gmail and Calendar access, and deploys it as a web app. When asked with a secret that only Switchboard holds (in the credential store), the script hands back a short-lived OAuth token. The tradeoff is that a Workspace admin can block Apps Script or web apps open to Anyone, so the bridge suits personal accounts better than locked-down work ones.

**A real desktop window instead of a browser tab.** Account management opens in its own window through pywebview (WebKit on macOS, Edge WebView2 on Windows). The page is still served by a small loopback server bound to 127.0.0.1 on a random port with a per-run key, because Google's sign-in has to return to a loopback address, and nothing listens once the window closes. Sign-in itself opens in the system browser because Google does not allow it inside embedded app windows.

**A native launcher on the Mac.** macOS 26 will not open an app bundle whose executable is a script, so `Switchboard.app` runs a tiny compiled C launcher (`launcher.c`) built by the installer with Apple's command line tools.

**Same app, two installers.** `mac/` and `windows/` hold the same `app/` folder with each system's installer, a private Python environment and shortcuts. The Mac version is the one in daily use; the Windows installer is written to match it but has not been re-tested since the app got its own window.

### Rejected or deferred

A hosted connector was not pursued because of where the tokens would live. Requiring a Google Cloud project for everyone was softened by the bridge rather than removed, since the Cloud client is still the more standard and more controllable path. GitHub and Notion writes were left out on purpose.

## Build plan

- [x] Local MCP server with labelled accounts for GitHub, Google Drive and Notion
- [x] Cross-account search with every result labelled by account
- [x] Secrets in Keychain or Windows Credential Manager
- [x] Installers that register Switchboard with the Claude desktop app and Claude Code
- [x] Drive writes: create, upload, replace, rename or move, trash
- [x] Gmail: search, read, label, draft, send after a yes
- [x] Google bridge through Apps Script, no Cloud project needed
- [x] Account manager in its own app window, native launcher on macOS (1.3.0)
- [x] Google Calendar: list, read, create, change, delete events, answer invites (1.4.0)
- [x] Bridge checks each Google permission when authorizing
- [ ] Re-test the Windows installer against the windowed app
- [ ] Write access for GitHub or Notion, if it ever proves worth the risk

## What this demonstrates

Scoping a tool around a real, specific job (several accounts per service in one conversation) rather than a generic integration list. Treating trust as a product decision: tokens stay on the machine, read-only by default, and anything that reaches other people waits for an explicit yes. Reducing setup friction where it actually blocked use (the Apps Script bridge) while being clear in the docs about where it will not work, such as admin-managed work accounts and Claude on the web.
