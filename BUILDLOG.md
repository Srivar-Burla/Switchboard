# Switchboard Build Log

A chronological record of decisions and observations while building Switchboard. Newest entries at the bottom.

These entries were reconstructed on 14 December 2026 from the repository's commit history and code, and from the Claude Code sessions on my Mac that installed, fixed, extended and published Switchboard between 29 November and 14 December 2026, together with the project notes kept alongside them. Version 1.0.0 itself was written in a cloud session before the Mac had it, and that session is not on this machine, so the log starts when 1.0.0 arrived on the Mac.

---

## Entry 1: Installing 1.0.0 on the Mac (29 November 2026)

**The first install was blocked by Claude Code's own safety check, not by a bug.** Version 1.0.0 arrived as an installer pack with read-only GitHub, Google Drive and Notion and an account page that opened in the browser. The installer script registers a new connector in both the Claude desktop config and the user-level Claude Code config, and auto mode refused to run it when the request came from the project's assistant rather than from me. It went through once I said "For now, install it on this mac". The installer backed up the existing Claude desktop config before editing it, and the connector answered an MCP `initialize` call as `switchboard` 1.0.0.

**Claude Code was registered separately, a few minutes later.** The `claude` command was not on the Mac yet, so the installer skipped that step and printed the `claude mcp add` line instead. When I said "Claude code is installed now", Switchboard was added at user scope so every project sees it, and `claude mcp get` reported it connected. I then added my work and personal GitHub accounts myself, and a read-only check confirmed each saved token worked by printing only the login it belongs to.

## Entry 2: The window that would not open (7 December 2026)

**"I am unable to open Switchboard GUI. How Do I open it when ever I want to?"** The page itself was fine. There was no real app, only a Terminal `.command` file, and each run started the page on a new random port with a new key and shut it down after 30 minutes idle. Any tab or bookmark from an earlier run just said "Forbidden", which looked like the app was broken. The fix was a real `/Applications/Switchboard.app`, pinned to the Dock and findable in Spotlight and Launchpad, that reopens the running page or starts it quietly in the background and writes a log to `~/Library/Logs/Switchboard.log` if it fails.

## Entry 3: Drive read and write, 1.1.0 (7 December 2026)

**I asked for "Google Drive for my 2 accounts with both read and write access", so Drive stopped being read-only.** The Google scope moved from read-only to full Drive, and Claude got five new tools: create a Doc, Sheet or folder, upload a local file, replace a file's text, rename or move, and move to trash, which can be undone. GitHub and Notion stayed read-only on purpose. The catch was setup: the standard path needs a Google Cloud project, an OAuth consent screen published out of Testing mode, and a Desktop client, all created in my own Google account.

## Entry 4: No Cloud project, and not rclone (7 December 2026)

**I could not create Google Cloud projects, so the standard sign-in was closed to me.** I asked whether both Drives could be connected without Cloud Console. Two options came back: Claude's built-in Google Drive connector, which holds one Google account per Claude account, and running Switchboard over rclone, which ships its own Google sign-in. My answer was "Even better if we can build all the required stuff in house instead of relying on rclone."

**Borrowing rclone's sign-in was the obvious shortcut, and it was turned down.** rclone's OAuth client ID and secret are public in its source, so Switchboard could have used them directly. But Google's consent screen would then say rclone, not Switchboard, Google's API terms treat misrepresenting a client as grounds for suspension, and that one client is shared by every rclone user, so it is throttled hard. What got built instead is the Drive bridge: Switchboard writes a script of about 30 lines for each Google account, I paste it at script.google.com, run it once to allow access and deploy it as a web app, then paste its URL back into Switchboard. When Switchboard calls it with a secret kept in the Keychain, the script returns a short-lived token, and everything else (search, read, create, upload, edit, move, trash) works as before. Apps Script makes its own hidden project, so Cloud Console never comes into it.

## Entry 5: Its own window, 1.2.0 (7 December 2026)

**I asked for Switchboard to be "a Standalone app similar to what we did for Snapnote and Deckdrop".** The account page moved into a pywebview window following DeckDrop's pattern, with a single running instance, so clicking the app again brings the same window forward. Google sign-in still opens in the system browser, because Google refuses sign-in inside embedded app windows, and the window notices on its own when sign-in is done. The Copy script button had to go through the app, because clipboard access from inside the window did not work.

**macOS 26 forced a compiled launcher.** An app bundle whose executable is a shell script will not open on macOS 26, so the bundle now runs a small C launcher that the installer compiles. Linking it against the newest SDK failed with an unknown architecture error, so the installer falls back to the 26.5 SDK, the same SDK mismatch DeckDrop had already worked around. The Windows pack was updated to match, with a Start menu and Desktop shortcut that opens the window, but it could not be tested.

## Entry 6: Making the bridge work on real accounts (7 December 2026)

**The first real run stalled at the authorize step, with no Allow window.** The fixes went into the steps rather than the code. A pop-up blocker can swallow Google's permission window, and when two Google accounts are signed in to the same Chrome, Apps Script's authorization can fail without saying anything. The rewritten steps in the app now start with doing the setup in an Incognito window signed in to only the account being added, and explain what the execution log shows when access is already granted. Choosing Make my script again now shows the same script, so closing the window halfway does not undo anything.

**The work deployment answered with a sign-in page.** It had been deployed for signed-in users of the work domain only. Changing "Who has access" to Anyone fixed it, which the work admin turned out to allow, so the work Drive connected and reading worked.

**Writing then failed, and the cause was the script, not Drive.** Apps Script decides which permissions to ask for by reading the code, and the first template never wrote anything, so Google granted read-only Drive access. The template now carries a line that never runs but mentions `DriveApp.createFile`, which is enough for Google to ask for full access. After I re-authorized and redeployed, a test Doc was created, read, edited, renamed and trashed on the work account. The same afternoon, an account added from outside the window did not appear in it, because the window loaded the list only once. It now refreshes every few seconds and whenever it comes to the front.

## Entry 7: A session that had not expired (8 December 2026)

**"My Drive session seems to have expired" was an old process, not an old token.** The work Drive still worked when tested from the Mac. Claude desktop was still running the connector process it had started the morning before, from before the bridge existed, and that copy reported bridge accounts as signed out. Quitting Claude with Cmd+Q and reopening it loaded the new code and the new Drive tools without signing in again. The same day, Spotlight did not seem to find the app even though its index listed it, so the app was re-registered with Launch Services and re-indexed.

## Entry 8: Gmail, 1.3.0 (10 December 2026)

**"Can you add Gmail to Switchboard" reused the bridge, so there was no new setup.** Gmail got search, read a whole thread, list labels, archive or mark read or label a thread, save a draft or reply, and send a draft. Claude is told to show the draft and wait for a yes before sending. Getting the work account working took two failures. The first test came back as insufficient scopes, because the script did not mention Gmail anywhere, so a second never-run line referencing `GmailApp` went into the template. The next came back as "Gmail API has not been used in project", because the script's hidden project also needs the Gmail API added as a service. Adding a service accepts Google's API terms, so that click was left to me. After it, a search, a thread read, the label list and a draft to myself (deleted straight after) all worked, and the install packs moved to 1.3.0.

## Entry 9: AI accounts as sources, looked into and parked (10 December 2026)

**I asked for "Multiple AI Accounts" so my AIs could read context from each other, and it was checked before anything was built.** Claude Code sessions are saved as files on the Mac, and OpenWork runs on OpenCode, which keeps projects and sessions in a local database, so both could be read directly and stay current. Cursor keeps chat history locally too, but in an undocumented format, so it would be best effort. claude.ai chats and Projects live only on Anthropic's servers, and the legitimate route is each account's data export, indexed as a snapshot. Pulling them through a browser login was ruled out because it goes against Anthropic's terms and breaks without warning. The plan was proposed and has not been built.

## Entry 10: Published as 1.3.0 (14 December 2026)

**"Let's also Put Switchboard up on Github".** The repository follows the DeckDrop and SnapNote layout: `mac/` and `windows/`, each with the app and its installer, plus a README, an MIT licence and a `.gitignore` that keeps out environments, logs, built apps, zips, keys and the accounts file. Every file was checked for tokens, secrets and bridge URLs before the first push, and only placeholders were found. Commits use my GitHub noreply address, so no email address is public. The GitHub tool on the Mac was only signed in to my work account, so my personal account was added through GitHub's device sign-in, the repository was created public under it, and the work account was made the active one again afterwards. The README records that the Mac version is in daily use and the Windows installer has not been tested since the app got its own window.

## Entry 11: Google Calendar, 1.4.0 (14 December 2026)

**"Can you add Google Calendar too to Switch Board" followed the Gmail pattern.** The new provider lists calendars and events across accounts, reads one event, creates, changes and deletes events, and answers invitations. Guests are only emailed when the person says so, and the server instructions treat anything that reaches other people (adding guests with notifications, replying to an invite, deleting a meeting that has guests) as needing an explicit yes first, the same rule as sending a Gmail draft. The template gained a never-run `CalendarApp` line, and the code was pushed as 1.4.0 within a few minutes of the ask.

**Connecting it on the work account did not go smoothly.** Re-authorizing the work script ran straight into Google forcing a password change on the work account, which only I could do, and changing it signed Chrome out of that account, so the next permission window never appeared. After I signed back in and allowed access, the token still had no Calendar permission.

## Entry 12: Checking each Google permission in the bridge (14 December 2026)

**Google's consent screen can grant some permissions and not others, and the bridge did not notice.** Google now shows Drive, Gmail and Calendar as separate checkboxes, and a box left unticked still lets the script's authorize step finish, so a partial grant looked like success and failed later inside Claude. Four minutes after 1.4.0, `authorize` was changed to also read the unread count and the default calendar's name. Both calls fail if their permission is missing, so the problem now shows at setup time, and the steps in the app say to tick every box. On the next try the work Calendar worked: three calendars and the coming week's events were listed, and a test event was created, renamed and deleted.

**What is still open.** My personal Google account is not connected to the bridge yet, the Windows installer is untested against the windowed app, and the AI sources from Entry 9 are a plan only.

## Entry 13: About and how to use (15 December 2026)

**I asked for a quick way to see what each app is, what it does and how to use it.** Switchboard 1.5.1 has an **About** button in the top bar (also F1 or ?) that opens a Linework card: what Switchboard is, what it can and can't do with each service, four steps from adding an account to asking Claude, a few things worth knowing, the version, the license, a GitHub link and Check for updates. The card comes from `static/linework/about.js`, the same file in every app that has a web page, with each app passing its own words.
