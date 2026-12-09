// Local-Brain feed: your last 3 Gmail inbox emails (sender, subject, time), the next 7 days of your Google Calendar and your
// package shipping emails (carrier, tracking number, arriving date), for the
// status panel on the Dell. Runs in YOUR Google account; only someone with the secret key below gets an answer. Read only:
// nothing is sent, changed or marked read. Paste all of this into a new project at script.google.com (made by Google-Feed-Setup.bat).
const KEY = '__KEY__';

function doGet(e) {
  if (!e || !e.parameter || e.parameter.k !== KEY) return out({error: 'wrong key'});
  const mail = GmailApp.getInboxThreads(0, 3).map(function (t) {
    const ms = t.getMessages(), m = ms[ms.length - 1];
    return {from: m.getFrom(), subject: m.getSubject(), t: m.getDate().getTime(), unread: t.isUnread()};
  });
  const now = new Date(), end = new Date(now.getTime() + 7 * 86400000), cal = [];
  CalendarApp.getAllCalendars().forEach(function (c) {
    if (c.isHidden()) return;
    c.getEvents(new Date(now.getTime() - 86400000), end).forEach(function (ev) {
      const all = ev.isAllDayEvent(), s = all ? ev.getAllDayStartDate() : ev.getStartTime(), f = all ? ev.getAllDayEndDate() : ev.getEndTime();
      cal.push({title: ev.getTitle(), where: ev.getLocation() || '', all_day: all, color: c.getColor(),
                begin: all ? Date.UTC(s.getFullYear(), s.getMonth(), s.getDate()) : s.getTime(),
                end: all ? Date.UTC(f.getFullYear(), f.getMonth(), f.getDate()) : f.getTime()});
    });
  });
  cal.sort(function (a, b) { return a.begin - b.begin; });
  var pkgs = [];
  try { pkgs = packages(now); } catch (err) { pkgs = [{error: String(err).slice(0, 100)}]; }
  return out({mail: mail, cal: cal.slice(0, 40), pkgs: pkgs, at: now.getTime()});
}

// Packages (Dec 7): shipping emails from the last 3 weeks: carrier, tracking number, status and the "arriving" date the email
// gives (Amazon emails usually have no tracking number, only "Arriving Tuesday"). Read only, like the rest.
function packages(now) {
  const q = 'newer_than:21d -in:spam -in:trash (subject:(shipped OR delivered OR "out for delivery" OR arriving OR "on its way" OR "on the way" OR tracking OR "delivery update" OR "has shipped" OR "your package") OR from:(shipment-tracking@amazon.com OR order-update@amazon.com OR ups.com OR usps.com OR fedex.com))';
  const seen = {}, list = [];
  GmailApp.search(q, 0, 40).forEach(function (t) {
    const ms = t.getMessages(), m = ms[ms.length - 1], subj = m.getSubject() || '', from = m.getFrom() || '';
    var body = ''; try { body = (m.getPlainBody() || '').slice(0, 20000); } catch (e) {}
    const txt = subj + '\n' + body, low = txt.toLowerCase(), fl = from.toLowerCase();
    var num = '', carrier = '', mm;
    if ((mm = txt.match(/\b1Z[0-9A-Z]{16}\b/))) { num = mm[0]; carrier = 'UPS'; }
    else if ((mm = txt.match(/\bTBA\d{12}\b/))) { num = mm[0]; carrier = 'Amazon'; }
    else if ((mm = txt.match(/\b(9[2345]\d{18,24})\b/))) { num = mm[1]; carrier = 'USPS'; }
    else if ((low.indexOf('fedex') >= 0) && (mm = txt.match(/\b(\d{12}|\d{15})\b/))) { num = mm[1]; carrier = 'FedEx'; }
    if (!carrier) carrier = fl.indexOf('amazon') >= 0 ? 'Amazon' : fl.indexOf('ups') >= 0 ? 'UPS' : fl.indexOf('usps') >= 0 ? 'USPS' : fl.indexOf('fedex') >= 0 ? 'FedEx' : '';
    const status = /\bdelivered\b/.test(subj.toLowerCase()) ? 'delivered' : /out for delivery|arriving today/.test(low) ? 'out for delivery'
                 : /shipped|on (its|the) way|in transit|tracking/.test(low) ? 'shipped' : /order(ed)?\b/.test(low) ? 'ordered' : 'update';
    var arriving = '';
    const am = txt.match(/(arriving|arrives|expected(?: delivery)?|estimated delivery(?: date)?|delivery date|now expected|get it|delivered by)\s*(?:by|on)?\s*[:\-]?\s*((?:today|tomorrow|overnight)[^\n.,]{0,24}|(?:mon|tues|wednes|thurs|fri|satur|sun)day(?:,?\s+(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2})?|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}(?:\s*-\s*\d{1,2})?|\d{1,2}\/\d{1,2}(?:\/\d{2,4})?)/i);
    if (am) arriving = am[2].replace(/\s+/g, ' ').trim();
    var item = ''; const qm = subj.match(/["\u201C]([^"\u201D]{3,80})["\u201D]/); if (qm) item = qm[1];
    const key = num || (carrier + '|' + (item || subj).slice(0, 40));
    if (seen[key]) return; seen[key] = 1;
    if (status === 'delivered' && now.getTime() - m.getDate().getTime() > 2 * 86400000) return;
    list.push({from: from, subject: subj.slice(0, 120), item: item, carrier: carrier, num: num, status: status, arriving: arriving, t: m.getDate().getTime()});
  });
  list.sort(function (a, b) { return b.t - a.t; });
  return list.slice(0, 12);
}

function out(o) { return ContentService.createTextOutput(JSON.stringify(o)).setMimeType(ContentService.MimeType.JSON); }
