/**
 * Claude Inbox – Drive upload endpoint for the Telegram bot.
 *
 * Setup (one time):
 *  1. Go to script.google.com > New project, paste this file in as Code.gs.
 *  2. Project Settings > Script Properties > add SECRET = the same long random
 *     string as APPS_SCRIPT_SECRET in the bot's settings.
 *  3. Deploy > New deployment > type "Web app".
 *     Execute as: Me.  Who has access: Anyone.
 *  4. Approve the permission prompt, copy the Web app URL into APPS_SCRIPT_URL.
 *
 * The bot sends JSON: {secret, folderId, files: [{name, mimeType, data(base64)}]}
 * Only the folder in ALLOWED_FOLDER_ID (or inside it) can be written to.
 */

var ALLOWED_FOLDER_ID = '1UwLTxjIS8mFYmmxK7RFWoREpgkrjmB5A'; // Claude Inbox

function doPost(e) {
  try {
    var body = JSON.parse(e.postData.contents);
    var secret = PropertiesService.getScriptProperties().getProperty('SECRET');
    if (!secret || body.secret !== secret) {
      return reply_({ ok: false, error: 'unauthorized' });
    }
    var folderId = body.folderId || ALLOWED_FOLDER_ID;
    if (folderId !== ALLOWED_FOLDER_ID) {
      return reply_({ ok: false, error: 'folder not allowed' });
    }
    var folder = DriveApp.getFolderById(folderId);
    var saved = [];
    (body.files || []).forEach(function (f) {
      var name = String(f.name || '').replace(/[\/\\]/g, '_');
      if (!name) throw new Error('file without a name');
      var bytes = Utilities.base64Decode(f.data || '');
      var blob = Utilities.newBlob(bytes, f.mimeType || 'application/octet-stream', name);
      var file = folder.createFile(blob);
      saved.push({ name: file.getName(), id: file.getId() });
    });
    return reply_({ ok: true, files: saved });
  } catch (err) {
    return reply_({ ok: false, error: String(err && err.message || err) });
  }
}

/** Lets you open the URL in a browser to check the deployment works. */
function doGet() {
  return reply_({ ok: true, status: 'Claude Inbox endpoint is running' });
}

function reply_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj))
    .setMimeType(ContentService.MimeType.JSON);
}
