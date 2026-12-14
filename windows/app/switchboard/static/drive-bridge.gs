/**
 * Switchboard Google bridge (Drive, Gmail and Calendar). Runs as you, in your own Google account.
 * It hands Switchboard (on your Mac) a short-lived Drive access token, and only
 * when the request carries the secret below, which Switchboard keeps in Keychain.
 */
const SWITCHBOARD_SECRET = "__SECRET__";

// Step 1: pick "authorize" next to Run (it is picked already), choose Run, and allow access.
function authorize() {
  const root = DriveApp.getRootFolder();
  // Never runs; these lines make Google ask for Drive read+write, Gmail and Calendar access.
  if (root === null) { DriveApp.createFile("x", "x"); GmailApp.createDraft("x", "x", "x"); CalendarApp.getDefaultCalendar().createEvent("x", new Date(), new Date()); }
  Logger.log("Authorized for " + Session.getEffectiveUser().getEmail());
  // These fail if a box was left unticked on Google's permission screen; run again and tick every box.
  Logger.log("Gmail: " + GmailApp.getInboxUnreadCount() + " unread");
  Logger.log("Calendar: " + CalendarApp.getDefaultCalendar().getName());
}

function doPost(e) {
  let req = {};
  try { req = JSON.parse((e && e.postData && e.postData.contents) || "{}"); } catch (err) {}
  if (!req.secret || req.secret !== SWITCHBOARD_SECRET) return reply_({ error: "Forbidden" });
  return reply_({
    email: Session.getEffectiveUser().getEmail(),
    token: ScriptApp.getOAuthToken(),
    expires_in: 3000,
  });
}

function doGet() {
  return reply_({ ok: true, app: "Switchboard Drive bridge" });
}


function reply_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
