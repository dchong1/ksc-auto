/* Focus the booking tab before 9:30 and 17:00 HKT, then click New Booking until the queue opens. */
importScripts("booking-time.js");

const BOOKING_URL = "https://booking.kscgolf.org.hk/";
const FOCUS_ALARM = "ksc-focus-booking";
const CLICK_ALARM = "ksc-click-booking";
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

function scheduleNext() {
  const now = Date.now();
  const next = KscBookingOpen.nextBookingOpenMs(now);
  chrome.alarms.create(FOCUS_ALARM, {
    when: Math.max(now + 250, next - KscBookingOpen.FOCUS_LEAD_MS),
  });
  chrome.alarms.create(CLICK_ALARM, { when: Math.max(now + 500, next) });
}

function schedule() {
  if (KscBookingOpen.dueBookingSlot(Date.now())) {
    chrome.alarms.create(CLICK_ALARM, { when: Date.now() + 400 });
    return;
  }
  scheduleNext();
}

function withBookingTab(callback) {
  chrome.tabs.query({ url: "https://booking.kscgolf.org.hk/*" }, function (tabs) {
    const list = tabs || [];
    const home = list.find(function (tab) {
      return KscBookingOpen.isHomeOrLogin(tab.url);
    });
    const tab = home || list[0];
    if (!tab) {
      chrome.tabs.create({ url: BOOKING_URL, active: true }, function (created) {
        if (created) callback(created, true);
      });
      return;
    }
    callback(tab, false);
  });
}

function focusBookingTab(reload) {
  withBookingTab(function (tab, created) {
    chrome.windows.update(tab.windowId, { focused: true }, function () {
      chrome.tabs.update(tab.id, { active: true }, function () {
        if (reload && !created) {
          chrome.tabs.reload(tab.id);
          postEvent({ event: "focus-reload", url: tab.url || "" });
          return;
        }
        postEvent({ event: "focus", url: tab.url || "" });
      });
    });
  });
}

function startClicker(tabId) {
  chrome.scripting.executeScript(
    {
      target: { tabId: tabId },
      files: ["booking-time.js"],
    },
    function () {
      if (chrome.runtime.lastError) {
        postEvent({ event: "clicker-error", attempt: 0, slot_ms: 0 });
        return;
      }
      chrome.scripting.executeScript({
        target: { tabId: tabId },
        func: function clickNewBookingUntilQueue() {
          if (globalThis.__kscNewBookingClicker) return;
          globalThis.__kscNewBookingClicker = true;
          const started = String(location.href || "");
          let attempts = 0;
          const end = Date.now() + 180000;
          const timer = setInterval(function () {
            const open = globalThis.KscBookingOpen;
            const href = String(location.href || "");
            if (
              !open ||
              Date.now() > end ||
              !open.dueBookingSlot(Date.now()) ||
              (href && href !== started) ||
              open.isQueueUrl(href)
            ) {
              clearInterval(timer);
              globalThis.__kscNewBookingClicker = false;
              return;
            }
            const control = open.findNewBookingControl(document);
            if (!control || typeof control.click !== "function") return;
            attempts += 1;
            try {
              control.click();
            } catch (error) {
              return;
            }
            if (attempts !== 1 && attempts % 25 !== 0) return;
            try {
              chrome.runtime.sendMessage({
                type: "ksc-log",
                event: "new-booking-click",
                attempt: attempts,
                slot_ms: open.dueBookingSlot(Date.now()) || 0,
              });
            } catch (error) {
              return;
            }
          }, 200);
        },
      });
      postEvent({ event: "clicker-start", attempt: 0, slot_ms: Date.now() });
    }
  );
}

function clickNewBooking() {
  withBookingTab(function (tab) {
    chrome.windows.update(tab.windowId, { focused: true }, function () {
      chrome.tabs.update(tab.id, { active: true }, function () {
        postEvent({ event: "focus", url: tab.url || "" });
        startClicker(tab.id);
      });
    });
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
  if (!alarm) return;
  if (alarm.name === FOCUS_ALARM) {
    focusBookingTab(true);
    return;
  }
  if (alarm.name !== CLICK_ALARM) return;
  clickNewBooking();
  scheduleNext();
});

chrome.runtime.onInstalled.addListener(schedule);
chrome.runtime.onStartup.addListener(schedule);
schedule();
