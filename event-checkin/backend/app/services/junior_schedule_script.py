"""Google-side schedule reader: send only recognized schedule rows and columns."""
import json

SCRIPT = r'''// Paste into Extensions > Apps Script in the connected workbook.
// Run installFestioScheduleSync once and approve your Google permissions.
// Only schedule cells are sent. Notes and unrelated extra columns are excluded.
const FESTIO = __FESTIO_CONFIG__;
function festioRoomKey(value) {
  return String(value || '').trim().toLowerCase().replace(/\s+/g, ' ').replace(/\s*\/\s*/g, '/');
}
function festioScheduleGrid(raw, config) {
  if (config.layout !== 'master') {
    const headers = new Set(['row_id','date','start','end','timezone','task','classroom','staff','required_staff','required_leads','required_support','duty_role']);
    let selected = [], found = false;
    return raw.map(row => {
      if (String(row[0] || '').trim().toLowerCase() === 'row_id') {
        selected = row.map((value, index) => headers.has(String(value || '').trim().toLowerCase()) ? index : -1).filter(index => index >= 0); found = true;
      }
      return found ? row.map((value, index) => selected.includes(index) ? value : '') : [];
    });
  }
  const support = new Set((config.supportRooms || []).map(festioRoomKey));
  let allowed = [];
  return raw.map(row => {
    const first = String(row[0] || '');
    if (/December\s+\d+,\s*\d{4}/i.test(first)) {
      allowed = []; return [first];
    }
    const header = row.slice(1,7).some(v => String(v || '').includes('Group A')) || row[1] === 'All Groups' || row.slice(1).some(v => support.has(festioRoomKey(v)));
    if (header) {
      allowed = row.map((value, column) => column > 0 && value && (column <= 6 || support.has(festioRoomKey(value))) ? column : -1).filter(column => column > 0);
      return row.map((value, column) => allowed.includes(column) ? value : '');
    }
    if (!/^\s*\d{1,2}:\d{2}\s*[ap]m\s*[-–]\s*\d{1,2}:\d{2}\s*[ap]m\s*$/i.test(first)) return [];
    return row.map((value, column) => column === 0 || allowed.includes(column) ? value : '');
  });
}
function syncFestioSchedule() {
  const book = SpreadsheetApp.openById(FESTIO.spreadsheetId);
  const sheet = book.getSheetByName(FESTIO.sheetName);
  if (!sheet) throw new Error('Configured schedule tab was not found: ' + FESTIO.sheetName);
  const first = FESTIO.layout === 'master' ? 4 : 1;
  const columns = Math.min(sheet.getLastColumn(), 40);
  const count = sheet.getLastRow() - first + 1;
  if (count < 1 || count > 2000 || columns < 1) throw new Error('Schedule must contain 1 to 2000 rows and at most 40 selected columns');
  const raw = sheet.getRange(first, 1, count, columns).getDisplayValues();
  const grid = festioScheduleGrid(raw, FESTIO);
  const result = UrlFetchApp.fetch(FESTIO.endpoint, {
    method: 'post', contentType: 'application/json', muteHttpExceptions: true,
    headers: {Authorization: 'Bearer ' + FESTIO.token},
    payload: JSON.stringify({spreadsheet_id: FESTIO.spreadsheetId, sheet_name: FESTIO.sheetName, grid: grid})
  });
  if (result.getResponseCode() >= 300) throw new Error('Festio sync failed: ' + result.getResponseCode());
}
function installFestioScheduleSync() {
  syncFestioSchedule();
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'syncFestioSchedule').forEach(t => ScriptApp.deleteTrigger(t));
  ScriptApp.newTrigger('syncFestioSchedule').timeBased().everyMinutes(5).create();
}
function stopFestioScheduleSync() {
  ScriptApp.getProjectTriggers().filter(t => t.getHandlerFunction() === 'syncFestioSchedule').forEach(t => ScriptApp.deleteTrigger(t));
}
'''

def build_script(config):
    return SCRIPT.replace('__FESTIO_CONFIG__', json.dumps(config))
