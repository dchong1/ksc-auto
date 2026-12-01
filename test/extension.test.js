const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const test = require("node:test");

const root = path.join(__dirname, "..");
const { start, isAllowedHost, isBlockedHost, isLoginRoute, normalizeSettings } = require(
  path.join(root, "content.js")
);

function makeInput(id) {
  const input = {
    id: id,
    _value: "",
    events: [],
    isConnected: true,
    dispatchEvent(event) {
      this.events.push({ type: event.type, bubbles: event.bubbles });
    },
  };
  Object.setPrototypeOf(input, FakeInput.prototype);
  return input;
}

function FakeInput() {}
Object.defineProperty(FakeInput.prototype, "value", {
  configurable: true,
  get() {
    return this._value;
  },
  set(value) {
    this._value = value;
    this.prototypeSets = this.prototypeSets || [];
    this.prototypeSets.push(value);
  },
});

function makeButton() {
  return {
    isConnected: true,
    clickCount: 0,
    click() {
      this.clickCount += 1;
    },
  };
}

function createHarness(initial) {
  const state = {
    pathname: initial.pathname || "/login",
    hostname: initial.hostname || "booking.kscgolf.org.hk",
    username: initial.username === undefined ? makeInput("username") : initial.username,
    password: initial.password === undefined ? makeInput("password") : initial.password,
    button: initial.button === undefined ? makeButton() : initial.button,
    root: initial.root === undefined ? { id: "root" } : initial.root,
  };
  const queries = [];
  const observers = [];
  const windowEvents = {};
  const storage = {
    username: initial.storedUsername === undefined ? "golfer@example.com" : initial.storedUsername,
    password: initial.storedPassword === undefined ? "correct horse" : initial.storedPassword,
    autoLoginEnabled: initial.autoLoginEnabled === undefined ? true : initial.autoLoginEnabled,
  };
  const storageListeners = [];

  function FakeMutationObserver(callback) {
    this.callback = callback;
    this.observeCalls = [];
    this.disconnected = false;
    observers.push(this);
  }
  FakeMutationObserver.prototype.observe = function (target, options) {
    this.observeCalls.push({ target, options });
    this.disconnected = false;
  };
  FakeMutationObserver.prototype.disconnect = function () {
    this.disconnected = true;
  };
  FakeMutationObserver.prototype.trigger = function () {
    this.callback([], this);
  };

  const history = {
    pushState(data, title, url) {
      if (typeof url === "string") state.pathname = url;
    },
    replaceState(data, title, url) {
      if (typeof url === "string") state.pathname = url;
    },
  };

  const win = {
    HTMLInputElement: FakeInput,
    Event: function Event(type, options) {
      this.type = type;
      this.bubbles = Boolean(options && options.bubbles);
    },
    MutationObserver: FakeMutationObserver,
    history: history,
    documentElement: { id: "document" },
    addEventListener(type, handler) {
      windowEvents[type] = windowEvents[type] || [];
      windowEvents[type].push(handler);
    },
  };

  const doc = {
    getElementById(id) {
      return id === "root" ? state.root : null;
    },
    querySelector(selector) {
      queries.push(selector);
      if (selector === "input#username") return state.username;
      if (selector === "input#password") return state.password;
      if (selector === 'button.login-btn[type="submit"]') return state.button;
      return null;
    },
    documentElement: win.documentElement,
  };

  const chromeApi = {
    runtime: { lastError: null },
    storage: {
      local: {
        get(defaults, callback) {
          callback(Object.assign({}, defaults, storage));
        },
      },
      onChanged: {
        addListener(listener) {
          storageListeners.push(listener);
        },
      },
    },
  };

  const controller = start({
    window: win,
    document: doc,
    location: {
      get hostname() {
        return state.hostname;
      },
      get pathname() {
        return state.pathname;
      },
    },
    chrome: chromeApi,
  });

  return {
    state,
    queries,
    observers,
    windowEvents,
    storage,
    storageListeners,
    history,
    controller,
  };
}

test("host guards accept only the booking site", () => {
  assert.equal(isAllowedHost("booking.kscgolf.org.hk"), true);
  assert.equal(isAllowedHost("booking.kscgolf.org.hk."), true);
  assert.equal(isAllowedHost("www.booking.kscgolf.org.hk"), false);
  assert.equal(isAllowedHost("booking.kscgolf.org.hk.evil.com"), false);
  assert.equal(isAllowedHost("noq.com.hk"), false);
  assert.equal(isBlockedHost("noq.com.hk"), true);
  assert.equal(isBlockedHost("queue.noq.com.hk"), true);
  assert.equal(isBlockedHost("noq.hk"), true);
  assert.equal(isBlockedHost("wait.noq.hk"), true);
  assert.equal(isBlockedHost("booking.kscgolf.org.hk"), false);
  assert.equal(isBlockedHost("noq.com.hk.evil.com"), false);
});

test("login route matcher", () => {
  assert.equal(isLoginRoute("/login"), true);
  assert.equal(isLoginRoute("/login/"), true);
  assert.equal(isLoginRoute("/members"), false);
  assert.equal(isLoginRoute("/not-login"), false);
  assert.equal(isLoginRoute("/login-help"), false);
});

test("settings require an explicit enabled flag and both credentials", () => {
  assert.equal(normalizeSettings({ autoLoginEnabled: true, username: "  a  ", password: "  b  " }).username, "a");
  assert.equal(normalizeSettings({ password: "  b  " }).password, "  b  ");
  assert.equal(normalizeSettings({ autoLoginEnabled: "true", username: "a", password: "b" }).autoLoginEnabled, false);
  assert.equal(normalizeSettings(null).autoLoginEnabled, false);
});

test("fills the React inputs and clicks Log In once", async () => {
  const harness = createHarness({});
  await harness.controller.ready;

  assert.equal(harness.controller.stopped, false);
  assert.equal(harness.state.username._value, "golfer@example.com");
  assert.equal(harness.state.password._value, "correct horse");
  assert.deepEqual(harness.state.username.prototypeSets, ["golfer@example.com"]);
  assert.deepEqual(harness.state.password.prototypeSets, ["correct horse"]);
  assert.deepEqual(harness.state.username.events, [
    { type: "input", bubbles: true },
    { type: "change", bubbles: true },
  ]);
  assert.deepEqual(harness.state.password.events, [
    { type: "input", bubbles: true },
    { type: "change", bubbles: true },
  ]);
  assert.equal(harness.state.button.clickCount, 1);
  assert.ok(harness.queries.includes("input#username"));
  assert.ok(harness.queries.includes("input#password"));
  assert.ok(harness.queries.includes('button.login-btn[type="submit"]'));
  assert.equal(harness.observers.length, 1);
  assert.equal(harness.observers[0].observeCalls[0].target, harness.state.root);
  assert.deepEqual(harness.observers[0].observeCalls[0].options, {
    childList: true,
    subtree: true,
  });

  harness.observers[0].trigger();
  harness.controller.evaluate();
  assert.equal(harness.state.button.clickCount, 1);
});

test("does not run until the login form mounts, then ignores a remount on the same visit", async () => {
  const harness = createHarness({
    username: null,
    password: null,
    button: null,
  });
  await harness.controller.ready;
  assert.equal(harness.observers.length, 1);

  harness.state.username = makeInput("username");
  harness.state.password = makeInput("password");
  harness.observers[0].trigger();
  assert.equal(harness.state.button, null);

  harness.state.button = makeButton();
  harness.observers[0].trigger();
  assert.equal(harness.state.button.clickCount, 1);
  assert.equal(harness.state.username._value, "golfer@example.com");

  const remounted = makeButton();
  harness.state.username = makeInput("username");
  harness.state.password = makeInput("password");
  harness.state.button = remounted;
  harness.observers[0].trigger();
  assert.equal(remounted.clickCount, 0);
});

test("a new /login visit after leaving is allowed exactly once", async () => {
  const harness = createHarness({});
  await harness.controller.ready;
  assert.equal(harness.state.button.clickCount, 1);

  harness.state.username = null;
  harness.state.password = null;
  harness.state.button = null;
  harness.history.pushState({}, "", "/members");
  harness.controller.evaluate();

  const nextButton = makeButton();
  harness.state.username = makeInput("username");
  harness.state.password = makeInput("password");
  harness.state.button = nextButton;
  harness.history.pushState({}, "", "/login");
  assert.equal(nextButton.clickCount, 1);

  harness.history.replaceState({}, "", "/login/");
  assert.equal(nextButton.clickCount, 1);
});

test("stays idle when auto-login is off or credentials are empty", async () => {
  const disabled = createHarness({ autoLoginEnabled: false });
  await disabled.controller.ready;
  assert.equal(disabled.state.button.clickCount, 0);
  assert.equal(disabled.observers.length, 0);
  assert.equal(disabled.history.pushState.name, "pushState");

  const empty = createHarness({ storedPassword: "" });
  await empty.controller.ready;
  assert.equal(empty.state.button.clickCount, 0);
  assert.equal(empty.state.username._value, "");
});

test("enabling auto-login from the popup submits the form already on screen", async () => {
  const harness = createHarness({ autoLoginEnabled: false });
  await harness.controller.ready;
  assert.equal(harness.state.button.clickCount, 0);

  harness.storage.autoLoginEnabled = true;
  harness.storageListeners[0](
    { autoLoginEnabled: { oldValue: false, newValue: true } },
    "local"
  );
  await Promise.resolve();
  assert.equal(harness.state.button.clickCount, 1);
  assert.equal(harness.observers.length, 1);
});

test("saving a corrected password allows one more attempt on the same page", async () => {
  const harness = createHarness({ storedPassword: "wrong" });
  await harness.controller.ready;
  assert.equal(harness.state.button.clickCount, 1);

  harness.state.button = makeButton();
  harness.state.username = makeInput("username");
  harness.state.password = makeInput("password");
  harness.storage.password = "better";
  harness.storageListeners[0]({ password: { oldValue: "wrong", newValue: "better" } }, "local");
  await Promise.resolve();
  assert.equal(harness.state.password._value, "better");
  assert.equal(harness.state.button.clickCount, 1);

  harness.observers[0].trigger();
  assert.equal(harness.state.button.clickCount, 1);
});

test("does not start on the waiting room or any other host", async () => {
  for (const hostname of ["queue.noq.com.hk", "noq.hk", "example.com"]) {
    const harness = createHarness({ hostname });
    await harness.controller.ready;
    assert.equal(harness.controller.stopped, true);
    assert.equal(harness.storageListeners.length, 0);
    assert.equal(harness.observers.length, 0);
    assert.equal(harness.state.button.clickCount, 0);
  }
});

test("client-side route to /login submits when the form is already rendered", async () => {
  const harness = createHarness({
    pathname: "/tee-times",
    username: null,
    password: null,
    button: null,
  });
  await harness.controller.ready;
  assert.notEqual(harness.history.pushState.name, "pushState");

  const button = makeButton();
  harness.state.username = makeInput("username");
  harness.state.password = makeInput("password");
  harness.state.button = button;
  harness.windowEvents.popstate.forEach((handler) => {
    harness.state.pathname = "/login";
    handler();
  });
  assert.equal(button.clickCount, 1);
});

test("new booking opens at 9:30 and 17:00 HKT and finds the card", () => {
  const open = require(path.join(root, "booking-time.js"));
  const before = Date.parse("2026-12-01T07:46:00+08:00");
  assert.equal(open.nextBookingOpenMs(before), Date.parse("2026-12-01T09:30:00+08:00"));
  const atOpen = Date.parse("2026-12-01T09:30:00+08:00");
  assert.equal(open.dueBookingSlot(atOpen), atOpen);
  assert.equal(open.dueBookingSlot(before), null);
  const afterMorning = Date.parse("2026-12-01T09:32:00+08:00");
  assert.equal(open.dueBookingSlot(afterMorning), atOpen);
  const afterGrace = Date.parse("2026-12-01T09:33:30+08:00");
  assert.equal(open.dueBookingSlot(afterGrace), null);
  assert.equal(open.nextBookingOpenMs(afterMorning), Date.parse("2026-12-01T17:00:00+08:00"));
  assert.equal(open.isHomeOrLogin("https://booking.kscgolf.org.hk/"), true);
  assert.equal(open.isHomeOrLogin("https://booking.kscgolf.org.hk/login"), true);
  assert.equal(open.isHomeOrLogin("https://booking.kscgolf.org.hk/tee-times"), false);
  assert.equal(open.isQueueUrl("https://queue.noq.com.hk/wait"), true);
  assert.equal(open.isQueueUrl("https://booking.kscgolf.org.hk/"), false);

  const card = { innerText: "New Booking Please note that the booking function will begin at 9:30 AM.", closest: () => null };
  const page = {
    querySelectorAll() {
      return [
        { innerText: "My Bookings", closest: () => null },
        card,
        { innerText: "Golf Bookings My Account New Booking Reservation Status and a lot of other page text", closest: () => null },
      ];
    },
  };
  assert.equal(open.findNewBookingControl(page), card);
});

test("manifest is locked to the booking site, storage, and document_idle", () => {
  const manifestPath = path.join(root, "manifest.json");
  const raw = fs.readFileSync(manifestPath, "utf8");
  const manifest = JSON.parse(raw);

  assert.equal(manifest.manifest_version, 3);
  assert.deepEqual(manifest.permissions, ["storage", "alarms", "tabs", "scripting"]);
  assert.deepEqual(manifest.host_permissions, [
    "http://127.0.0.1:8765/*",
    "https://booking.kscgolf.org.hk/*",
  ]);
  assert.equal(manifest.background.service_worker, "background.js");
  assert.equal(manifest.action.default_popup, "popup.html");
  assert.equal(manifest.content_scripts.length, 1);
  assert.deepEqual(manifest.content_scripts[0].matches, ["https://booking.kscgolf.org.hk/*"]);
  assert.equal(manifest.content_scripts[0].run_at, "document_idle");
  assert.equal(manifest.content_scripts[0].all_frames, false);
  assert.deepEqual(manifest.content_scripts[0].js, ["booking-time.js", "content.js"]);
  assert.doesNotMatch(JSON.stringify(manifest.content_scripts), /noq/i);
  assert.doesNotMatch(JSON.stringify(manifest.permissions), /noq/i);
  assert.equal(fs.existsSync(path.join(root, "popup.html")), true);
  assert.equal(fs.existsSync(path.join(root, "popup.css")), true);
  assert.equal(fs.existsSync(path.join(root, "popup.js")), true);
});
