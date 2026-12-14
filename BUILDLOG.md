# Switchboard Build Log

A chronological record of decisions and observations while building Switchboard. Newest entries at the bottom.

These entries were reconstructed on 14 December 2026 from the repository's commit history and code. Switchboard was built on my Mac before it was published, and those build sessions are not on the machine this log was written from, so the history before 1.3.0 is summarised in a single entry rather than told step by step.

---

## Entry 1: Before the repo, up to 1.3.0 (to 14 December 2026)

**The repo starts at 1.3.0, not 0.1.** The first commit already holds GitHub, Google Drive, Gmail and Notion, Mac and Windows installers, a standalone app window and the Google bridge. The version number says there were earlier releases in daily use before it was published, but I have no record of their order here, so I am not going to guess at it.

**The code records a few decisions that clearly came from hitting problems.** `window.py` explains that the account page is still served by a loopback server on a random port with a per-run key, because Google's sign-in has to return to a loopback address, while the page itself now sits in a pywebview window instead of a browser tab. The Mac README explains `launcher.c`: macOS 26 refuses to open an app whose executable is a script, so the app bundle runs a tiny compiled launcher. `store.py` rejects a Google "Web application" client with a message telling the user to create a Desktop app client instead, since the two look alike in Google Cloud and only the Desktop type works with a loopback sign-in. `claude_config.py` swaps `pythonw.exe` for `python.exe` when registering the connector, because stdio needs the console interpreter on Windows.

**The Google bridge exists because the Cloud project setup was the real barrier.** The standard Drive setup asks for a Google Cloud project, an OAuth consent screen published out of Testing mode, and a Desktop client JSON. The bridge replaces all of that with an Apps Script the user pastes, runs once and deploys as a web app. It only returns a short-lived token when the request carries a secret Switchboard keeps in the credential store. The README is explicit that a Workspace admin can block this, so it is a fix for personal accounts first.

## Entry 2: Published as 1.3.0 (14 December 2026, morning)

**First public commit: one local connector for work and personal GitHub, Google Drive, Gmail and Notion.** Fifty files: the same `app/` folder under `mac/` and `windows/`, each with its own installer. The installers make a private Python environment, add a Switchboard app (Start menu shortcuts, or Switchboard.app in Applications), register the connector with both the Claude desktop app and Claude Code, and open the window. The README records that the Mac version is in daily use on macOS 26 and that the Windows installer has not been re-tested since the app got its own window, rather than implying both were equally checked.

## Entry 3: Google Calendar, 1.4.0 (14 December 2026, afternoon)

**Calendar was added on the same Google accounts, with the same consent rule as Gmail.** The new provider lists calendars and events across accounts, reads one event, creates, changes and deletes events, and answers invitations. The interesting part is not the API calls but the guardrail: guests are only emailed when the person says so, and the server instructions treat anything that reaches other people (adding guests with notifications, replying to an invite, deleting a meeting that has guests) as needing an explicit yes first. That mirrors the existing rule that a Gmail draft is shown before it is sent. The Apps Script bridge was extended to ask for Calendar access alongside Drive and Gmail, so bridge users got Calendar without a Cloud project either.

## Entry 4: Checking each Google permission in the bridge (14 December 2026)

**Google's consent screen can grant some scopes and not others, and the bridge did not notice.** Google may show Drive, Gmail and Calendar as separate checkboxes, sometimes one at a time, and a user can allow the script with a box left unticked. The authorize step only logged "Authorized for" plus the email, so a partial grant looked like success and failed later inside Claude. Four minutes after 1.4.0, the script's `authorize` function was changed to also read the unread count and the default calendar's name. Both calls fail if their permission is missing, so the execution log now shows the problem at setup time. The setup instructions in the app were updated to say to tick every box and what the log should show when it worked.
