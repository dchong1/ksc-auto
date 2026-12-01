/* Focus the booking tab shortly before 9:30 and 17:00 HKT, then let content.js click New Booking. */
importScripts("booking-time.js");

const BOOKING_URL = "https://booking.kscgolf.org.hk/";
const ALARM = "ksc-new-booking";
const LOG_URL = "http://127.0.0.1:8765/log";

function postEvent(event) {
  const body = Object.assign({ at_ms: Date.now() }, event);
  try {
    chrome.storage.local.get({ kscQueueLog: [] }, function (items) {
      const prior = Array.isArray(items.kscQueueLog) ? items.kscQueueLog : [];
      prior.push(body);
      chrome.storage.local.set({ kscQueueLog: prior.slice(-200) });
    });
  } catch (error) {
    /* storage is a backup; the file log is the record used for analysis */
  }
  fetch(LOG_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  }).catch(function () {});
}

function schedule() {
  const now = Date.now();
  const next = KscBookingOpen.nextBookingOpenMs(now);
  const when = Math.max(now + 250, next - KscBookingOpen.FOCUS_LEAD_MS);
  chrome.alarms.create(ALARM, { when: when });
}

function focusBookingTab() {
  chrome.tabs.query({ url: "https://booking.kscgolf.org.hk/*" }, function (tabs) {
    const list = tabs || [];
    const home = list.find(function (tab) {
      return KscBookingOpen.isHomeOrLogin(tab.url);
    });
    if (home) {
      chrome.windows.update(home.windowId, { focused: true });
      chrome.tabs.update(home.id, { active: true });
      chrome.tabs.reload(home.id);
      postEvent({ event: "focus-reload", url: home.url || "" });
      return;
    }
    if (!list.length) {
      chrome.tabs.create({ url: BOOKING_URL, active: true });
      return;
    }
    chrome.windows.update(list[0].windowId, { focused: true });
    chrome.tabs.update(list[0].id, { active: true });
  });
}

chrome.runtime.onMessage.addListener(function (message) {
  if (!message || message.type !== "ksc-log" || !message.event) return;
  postEvent({
    event: message.event,
    attempt: message.attempt || 0,
    slot_ms: message.slot_ms || 0,
  });
});

chrome.tabs.onUpdated.addListener(function (tabId, changeInfo, tab) {
  const url = (changeInfo && changeInfo.url) || (tab && tab.url) || "";
  if (!KscBookingOpen.isQueueUrl(url)) return;
  postEvent({ event: "queue-page", url: url, tabId: tabId });
});

chrome.alarms.onAlarm.addListener(function (alarm) {
  if (!alarm || alarm.name !== ALARM) return;
  focusBookingTab();
  schedule();
});

chrome.runtime.onInstalled.addListener(schedule);
chrome.runtime.onStartup.addListener(schedule);
schedule();
