# Switchboard: Product Context

## Origin

I work across two of everything: a work GitHub and a personal one, a work Google account and a personal one, and a Claude account for each side. A hosted connector signs in to one account per service, and it belongs to whichever Claude account set it up, so half of my work was always out of reach from any one conversation.

Switchboard is one local connector that holds all of those accounts at once and gives each a short name, so Claude can search across them or act on one of them by name. It started as read-only access to GitHub, Google Drive and Notion. Most of what it does now came from me hitting a wall while using it. "I want to set up Google Drive for my 2 accounts with both read and write access" gave it Drive writes. Not being able to create Google Cloud projects gave it the Google bridge. "Can you add Gmail to Switchboard" and "Can you add Google Calendar too" followed once the bridge existed.

## The user and the job

The user is one person with several accounts per service who uses the Claude desktop app or Claude Code on their own computer. The job is: "let Claude see and act on all my accounts in one conversation, without me copying things between them, and without handing my tokens to another server."

That framing ruled out a hosted service early. Tokens for a work GitHub or a work Gmail are not something I want sitting on someone else's machine, and a local connector is what the Claude desktop app and Claude Code already know how to start.

## Product decisions and tradeoffs

**Local stdio MCP server, registered in both Claude apps.** The installer writes Switchboard into the Claude desktop config and runs `claude mcp add` for Claude Code. Both read their local connector list from the computer's user profile, not from the Claude account, so whichever Claude account is signed in sees the same accounts. The cost is reach: Claude on the web and on a phone cannot use a local connector, and a company that manages Claude can switch local connectors off. The README says both plainly. One side effect showed up in use: Claude keeps running the connector process it started, so after an update it has to be quit and reopened before the new tools appear.

**Every tool takes an account label, and search defaults to all accounts.** Search results carry the label they came from, and tools that read or change a single item need the label. This keeps the model from guessing which account an item lives in and makes cross-account questions one call.

**Secrets in the operating system's credential store.** Tokens, the Google client secret and each bridge's shared secret live in Windows Credential Manager or the macOS Keychain through `keyring`. The account list itself (service, label, who it signs in as) is a small JSON file with no secrets in it. Nothing is sent anywhere except GitHub, Google and Notion.

**Read-only where possible, explicit consent where not.** GitHub and Notion are read-only. Drive can create, upload, replace, rename, move and trash, and trash can be undone. Gmail can label, archive, draft and send, but the server instructions tell Claude to show the draft and get a yes before `gmail_send_draft`. Calendar can create, change and delete events and answer invitations, and anything that emails other people (guests, invite replies, deleting a meeting with guests) needs the person's yes first. Tools carry read-only and destructive hints so the Claude apps can ask for approval where it matters.

**Two ways into Google, and why the second one exists.** The standard path is a Google Cloud project with a Desktop OAuth client the user creates themselves, published out of Testing mode so Google does not sign them out every seven days. I could not create Google Cloud projects, so that path was closed to me. The first alternatives were Claude's built-in Drive connector, which holds one Google account per Claude account, and running Switchboard over rclone. I asked for neither: "Even better if we can build all the required stuff in house instead of relying on rclone." Reusing rclone's public OAuth client was ruled out outright, because Google's consent screen would then say rclone rather than Switchboard, Google's terms treat misrepresenting a client as grounds for suspension, and that client is shared by every rclone user and throttled hard.

What got built instead is the Google bridge. Switchboard writes a short Apps Script for each Google account, the user pastes it at script.google.com, runs it once to grant access, and deploys it as a web app. When asked with a secret that only Switchboard holds, the script hands back a short-lived OAuth token, and Switchboard calls the Drive, Gmail and Calendar APIs with it. Apps Script creates its own hidden project, so nobody opens Cloud Console. The tradeoffs are real: a Workspace admin can block Apps Script or web apps open to Anyone, each new Google service needs the script re-authorized and its API added as a service, and Google's consent screen now lets people untick individual permissions, so the script checks each one when it is authorized.

**A real desktop window instead of a browser tab.** I asked for Switchboard to be "a Standalone app similar to what we did for Snapnote and Deckdrop". Account management opens in its own window through pywebview (WebKit on macOS, Edge WebView2 on Windows), one window at a time. The page is still served by a small loopback server bound to 127.0.0.1 on a random port with a per-run key, because Google's sign-in has to return to a loopback address, and nothing listens once the window closes. Sign-in itself opens in the system browser because Google does not allow it inside embedded app windows. The window refreshes its account list every few seconds and whenever it comes to the front, so an account added from elsewhere shows up.

**A native launcher on the Mac.** macOS 26 will not open an app bundle whose executable is a script, so `Switchboard.app` runs a tiny compiled C launcher (`launcher.c`) built by the installer with Apple's command line tools. The installer falls back to an older SDK when the newest one cannot link it.

**Same app, two installers.** `mac/` and `windows/` hold the same `app/` folder with each system's installer, a private Python environment and shortcuts. The Mac version is the one in daily use; the Windows installer is written to match it but has not been tested since the app got its own window.

### Rejected or deferred

A hosted connector was not pursued because of where the tokens would live. Reusing rclone's OAuth client was rejected for the reasons above, and depending on rclone itself was set aside in favour of the bridge. Requiring a Google Cloud project for everyone was softened by the bridge rather than removed, since the Cloud client is still the more standard and more controllable path. GitHub and Notion writes were left out on purpose.

Reading my other AI tools through Switchboard has been looked into but not built. I asked for "Multiple AI Accounts" so each AI could get read-only context from the others. Claude Code sessions and OpenWork's projects are stored locally and could be read directly, Cursor's history is stored in an undocumented format, and claude.ai chats and Projects can only be reached through each account's data export, since reading them through a browser login would go against Anthropic's terms.

## Build plan

- [x] Local MCP server with labelled accounts for GitHub, Google Drive and Notion, read-only (1.0.0)
- [x] Cross-account search with every result labelled by account
- [x] Secrets in Keychain or Windows Credential Manager
- [x] Installers that register Switchboard with the Claude desktop app and Claude Code
- [x] A proper Mac app in Applications, the Dock and Spotlight instead of a Terminal shortcut
- [x] Drive writes: create, upload, replace, rename or move, trash (1.1.0)
- [x] Google bridge through Apps Script, no Cloud project needed
- [x] Account manager in its own app window, native launcher on macOS (1.2.0)
- [x] Gmail: search, read, label, draft, send after a yes (1.3.0)
- [x] Published on GitHub (1.3.0)
- [x] Google Calendar: list, read, create, change, delete events, answer invites (1.4.0)
- [x] Bridge checks each Google permission when authorizing
- [ ] Test the Windows installer against the windowed app
- [ ] Read-only AI sources: Claude Code sessions, OpenWork, Cursor, claude.ai exports
- [ ] Write access for GitHub or Notion, if it ever proves worth the risk

## What this demonstrates

Scoping a tool around a real, specific job (several accounts per service in one conversation) rather than a generic integration list, and letting real blockers shape it: the bridge exists because the standard Google setup was closed to me, not because it was on a plan. Treating trust as a product decision: tokens stay on the machine, read-only by default, anything that reaches other people waits for an explicit yes, and a shortcut that would have meant posing as another app was turned down. Being clear in the docs about where it will not work, such as admin-managed work accounts and Claude on the web.
