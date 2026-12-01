/**
 * Hong Kong booking-open clock and the New Booking control finder.
 * Loaded by the extension service worker, which also injects it into the booking tab.
 */
(function (root, factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  root.KscBookingOpen = api;
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  const GRACE_MS = 3 * 60 * 1000;
  const FOCUS_LEAD_MS = 15 * 1000;

  function hktParts(nowMs) {
    const fmt = new Intl.DateTimeFormat("en-US", {
      timeZone: "Asia/Hong_Kong",
      hourCycle: "h23",
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
    const bag = { year: "1970", month: "01", day: "01", hour: "00", minute: "00", second: "00" };
    fmt.formatToParts(new Date(nowMs)).forEach(function (part) {
      if (part.type !== "literal") bag[part.type] = part.value;
    });
    if (Number(bag.hour) === 24) bag.hour = "00";
    return bag;
  }

  function midnightMs(parts) {
    return Date.parse(
      parts.year + "-" + parts.month + "-" + parts.day + "T00:00:00+08:00"
    );
  }

  function todayOpens(nowMs) {
    const midnight = midnightMs(hktParts(nowMs));
    return [midnight + (9 * 60 + 30) * 60000, midnight + 17 * 60 * 60000];
  }

  function nextBookingOpenMs(nowMs) {
    const midnight = midnightMs(hktParts(nowMs));
    const candidates = todayOpens(nowMs).concat([midnight + 86400000 + (9 * 60 + 30) * 60000]);
    for (let i = 0; i < candidates.length; i++) {
      if (candidates[i] > nowMs) return candidates[i];
    }
    return candidates[candidates.length - 1];
  }

  function dueBookingSlot(nowMs) {
    const opens = todayOpens(nowMs);
    for (let i = 0; i < opens.length; i++) {
      if (nowMs >= opens[i] && nowMs < opens[i] + GRACE_MS) return opens[i];
    }
    return null;
  }

  function isNewBookingText(text) {
    const flat = String(text || "").replace(/\s+/g, " ").trim();
    return /^New Booking\b/i.test(flat);
  }

  function findNewBookingControl(root) {
    if (!root || typeof root.querySelectorAll !== "function") return null;
    const nodes = root.querySelectorAll("a, button, [role='button'], h1, h2, h3, h4, div, span, p, li");
    let best = null;
    let bestLen = Infinity;
    for (let i = 0; i < nodes.length; i++) {
      const el = nodes[i];
      const text = String(el.innerText || el.textContent || "").replace(/\s+/g, " ").trim();
      if (!isNewBookingText(text)) continue;
      if (text.length < bestLen) {
        best = el;
        bestLen = text.length;
      }
    }
    if (!best) return null;
    if (typeof best.closest === "function") {
      const clickable = best.closest("a, button, [role='button']");
      if (clickable) return clickable;
    }
    return best;
  }

  function isQueueUrl(url) {
    try {
      const host = new URL(url).hostname.replace(/\.$/, "").toLowerCase();
      return (
        host === "noq.hk" ||
        host.endsWith(".noq.hk") ||
        host === "noq.com.hk" ||
        host.endsWith(".noq.com.hk")
      );
    } catch (error) {
      return false;
    }
  }
  function isHomeOrLogin(url) {
    try {
      const parsed = new URL(url);
      const host = parsed.hostname.replace(/\.$/, "").toLowerCase();
      if (host !== "booking.kscgolf.org.hk") return false;
      const path = parsed.pathname.replace(/\/+$/, "") || "/";
      return path === "/" || path === "/login";
    } catch (error) {
      return false;
    }
  }

  return {
    GRACE_MS: GRACE_MS,
    FOCUS_LEAD_MS: FOCUS_LEAD_MS,
    nextBookingOpenMs: nextBookingOpenMs,
    dueBookingSlot: dueBookingSlot,
    isNewBookingText: isNewBookingText,
    findNewBookingControl: findNewBookingControl,
    isHomeOrLogin: isHomeOrLogin,
    isQueueUrl: isQueueUrl,
  };
});
