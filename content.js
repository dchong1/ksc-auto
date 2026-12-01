/**
 * Fills and submits the Kau Sai Chau booking login once per /login visit.
 * Chrome injects this file only on https://booking.kscgolf.org.hk/*.
 * It never matches the RedSo NoQ waiting room, and it bails out if it is
 * ever loaded on any other host.
 */
(function (factory) {
  const api = factory();
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else if (typeof window !== "undefined") {
    api.start();
  }
})(function () {
  const bookingOpen = (function () {
    if (typeof KscBookingOpen !== "undefined") return KscBookingOpen;
    if (typeof require === "function") {
      try {
        return require("./booking-time.js");
      } catch (error) {
        return null;
      }
    }
    return null;
  })();

  const ALLOWED_HOST = "booking.kscgolf.org.hk";
  const USERNAME_SELECTOR = "input#username";
  const PASSWORD_SELECTOR = "input#password";
  const SUBMIT_SELECTOR = 'button.login-btn[type="submit"]';

  function isBlockedHost(hostname) {
    const host = String(hostname || "").trim().toLowerCase().replace(/\.$/, "");
    return (
      host === "noq.hk" ||
      host.endsWith(".noq.hk") ||
      host === "noq.com.hk" ||
      host.endsWith(".noq.com.hk")
    );
  }

  function isAllowedHost(hostname) {
    const host = String(hostname || "").trim().toLowerCase().replace(/\.$/, "");
    return host === ALLOWED_HOST;
  }

  function isLoginRoute(pathname) {
    const path = String(pathname || "/").replace(/\/+$/, "") || "/";
    return /\/login$/.test(path);
  }

  function normalizeSettings(items) {
    const source = items || {};
    return {
      username: typeof source.username === "string" ? source.username.trim() : "",
      password: typeof source.password === "string" ? source.password : "",
      autoLoginEnabled: source.autoLoginEnabled === true,
    };
  }

  function settingsAreReady(settings) {
    return Boolean(
      settings &&
        settings.autoLoginEnabled &&
        settings.username &&
        settings.password
    );
  }

  function start(overrides) {
    const win = (overrides && overrides.window) || window;
    const doc = (overrides && overrides.document) || win.document;
    const loc = (overrides && overrides.location) || win.location;
    const chromeApi =
      (overrides && overrides.chrome) ||
      (typeof chrome !== "undefined" ? chrome : null);

    if (!isAllowedHost(loc.hostname) || isBlockedHost(loc.hostname)) {
      return {
        stopped: true,
        ready: Promise.resolve(),
        evaluate: function () {},
      };
    }

    let settings = normalizeSettings(null);
    let active = false;
    let consumed = false;
    let pendingReset = false;
    let observer = null;
    let navigationHooked = false;
    let settingsGeneration = 0;
    let bookingTimer = null;
    let bookingTimerRepeat = false;
    let bookingAttempts = 0;

    function later(fn, ms, repeat) {
      const setTimer = repeat
        ? win.setInterval || setInterval
        : win.setTimeout || setTimeout;
      const id = setTimer(fn, ms);
      if (id && typeof id.unref === "function") id.unref();
      return id;
    }

    function clearBookingTimer() {
      if (bookingTimer == null) return;
      const clearTimer = bookingTimerRepeat
        ? win.clearInterval || clearInterval
        : win.clearTimeout || clearTimeout;
      clearTimer(bookingTimer);
      bookingTimer = null;
      bookingTimerRepeat = false;
    }

    function slotKey(startMs) {
      return "ksc-new-booking-" + startMs;
    }

    function alreadyClicked(startMs) {
      try {
        const store = win.sessionStorage;
        return Boolean(store && store.getItem(slotKey(startMs)) === "1");
      } catch (error) {
        return false;
      }
    }

    function markClicked(startMs) {
      try {
        if (win.sessionStorage) win.sessionStorage.setItem(slotKey(startMs), "1");
      } catch (error) {
        return;
      }
    }

    function armBookingClick() {
      clearBookingTimer();
      if (!active || !bookingOpen) return;
      const now = Date.now();
      const due = bookingOpen.dueBookingSlot(now);
      if (due && !alreadyClicked(due)) {
        bookingAttempts = 0;
        bookingTimerRepeat = true;
        bookingTimer = later(function () {
          const slot = bookingOpen.dueBookingSlot(Date.now());
          if (!slot || alreadyClicked(slot)) {
            clearBookingTimer();
            armBookingClick();
            return;
          }
          const control = bookingOpen.findNewBookingControl(doc);
          if (!control || typeof control.click !== "function") return;
          bookingAttempts += 1;
          try {
            control.click();
          } catch (error) {
            return;
          }
          if (chromeApi && chromeApi.runtime && chromeApi.runtime.sendMessage) {
            chromeApi.runtime.sendMessage({
              type: "ksc-log",
              event: "new-booking-click",
              attempt: bookingAttempts,
              slot_ms: slot,
            });
          }
          if (bookingAttempts >= 3) {
            markClicked(slot);
            clearBookingTimer();
          }
        }, 250, true);
        return;
      }
      const next = bookingOpen.nextBookingOpenMs(now);
      const delay = Math.max(0, next - now);
      bookingTimerRepeat = delay <= 20000;
      bookingTimer = later(
        function () {
          armBookingClick();
        },
        delay > 20000 ? delay - 15000 : 20,
        bookingTimerRepeat
      );
    }

    function readSettings() {
      const empty = normalizeSettings(null);
      return new Promise(function (resolve) {
        if (!chromeApi || !chromeApi.storage || !chromeApi.storage.local) {
          resolve(empty);
          return;
        }
        try {
          chromeApi.storage.local.get(
            { username: "", password: "", autoLoginEnabled: false },
            function (items) {
              const runtime = chromeApi.runtime;
              if (runtime && runtime.lastError) {
                resolve(empty);
                return;
              }
              resolve(normalizeSettings(items));
            }
          );
        } catch (error) {
          resolve(empty);
        }
      });
    }

    function loginFields() {
      return {
        username: doc.querySelector(USERNAME_SELECTOR),
        password: doc.querySelector(PASSWORD_SELECTOR),
        button: doc.querySelector(SUBMIT_SELECTOR),
      };
    }

    function setNativeValue(input, value) {
      const descriptor = Object.getOwnPropertyDescriptor(
        win.HTMLInputElement.prototype,
        "value"
      );
      const setter = descriptor && descriptor.set;
      if (typeof setter === "function") {
        setter.call(input, value);
      } else {
        input.value = value;
      }
      input.dispatchEvent(new win.Event("input", { bubbles: true }));
      input.dispatchEvent(new win.Event("change", { bubbles: true }));
    }

    function evaluate() {
      if (!active) return;

      const onLogin = isLoginRoute(loc.pathname);
      const fields = loginFields();
      const inputsPresent = Boolean(fields.username && fields.password);
      const formReady = Boolean(inputsPresent && fields.button);

      // A visit ends only after we have left /login and the form is gone.
      // A failed login that stays on /login cannot arm another attempt.
      if (!onLogin && !inputsPresent) {
        if (consumed) pendingReset = true;
        return;
      }

      if (pendingReset && (onLogin || inputsPresent)) {
        consumed = false;
        pendingReset = false;
      }

      if (!formReady || consumed) return;
      if (!onLogin && !inputsPresent) return;

      consumed = true;
      try {
        setNativeValue(fields.username, settings.username);
        setNativeValue(fields.password, settings.password);
        // Click in this same turn. A timer would be throttled if the tab is
        // still in the background when the waiting room redirects here.
        if (typeof fields.button.click === "function") {
          fields.button.click();
        }
      } catch (error) {
        return;
      }
    }

    function ensureObserver() {
      if (observer || typeof win.MutationObserver !== "function") return;
      const root = doc.getElementById("root");
      const target = root || doc.documentElement;
      if (!target) return;
      observer = new win.MutationObserver(function () {
        const nextRoot = doc.getElementById("root");
        if (!root && nextRoot && observer) {
          observer.disconnect();
          observer = null;
          ensureObserver();
        }
        evaluate();
      });
      observer.observe(target, {
        childList: true,
        subtree: true,
      });
    }

    function installNavigationHooks() {
      if (navigationHooked) return;
      navigationHooked = true;
      const hist = win.history;
      if (hist) {
        const wrap = function (original) {
          return function () {
            const result = original.apply(this, arguments);
            evaluate();
            return result;
          };
        };
        if (typeof hist.pushState === "function") {
          hist.pushState = wrap(hist.pushState);
        }
        if (typeof hist.replaceState === "function") {
          hist.replaceState = wrap(hist.replaceState);
        }
      }
      if (typeof win.addEventListener === "function") {
        win.addEventListener("popstate", evaluate);
        win.addEventListener("hashchange", evaluate);
      }
    }

    function activate() {
      active = true;
      installNavigationHooks();
      ensureObserver();
      evaluate();
      armBookingClick();
    }

    function deactivate() {
      active = false;
      clearBookingTimer();
      if (observer) {
        observer.disconnect();
        observer = null;
      }
    }

    function applySettings(resetAttempt) {
      const generation = ++settingsGeneration;
      return readSettings().then(function (next) {
        if (generation !== settingsGeneration) return;
        settings = next;
        // A saved credential edit is a new instruction. Clear the lock only
        // once those values are in hand, so a failed attempt cannot replay
        // the previous password while storage is still loading.
        if (resetAttempt) {
          consumed = false;
          pendingReset = false;
        }
        if (!settingsAreReady(settings)) {
          deactivate();
          return;
        }
        activate();
      });
    }

    if (chromeApi && chromeApi.storage && chromeApi.storage.onChanged) {
      chromeApi.storage.onChanged.addListener(function (changes, area) {
        if (area !== "local") return;
        if (!changes.username && !changes.password && !changes.autoLoginEnabled) {
          return;
        }
        applySettings(Boolean(changes.username || changes.password));
      });
    }

    const ready = applySettings();
    return {
      stopped: false,
      ready: ready,
      evaluate: evaluate,
    };
  }

  return {
    start: start,
    isBlockedHost: isBlockedHost,
    isAllowedHost: isAllowedHost,
    isLoginRoute: isLoginRoute,
    normalizeSettings: normalizeSettings,
  };
});
