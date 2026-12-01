(function () {
  const usernameInput = document.getElementById("username");
  const passwordInput = document.getElementById("password");
  const autoLoginInput = document.getElementById("auto-login");
  const togglePasswordButton = document.getElementById("toggle-password");
  const form = document.getElementById("settings-form");
  const saveButton = document.getElementById("save");
  const status = document.getElementById("status");

  function setStatus(message, tone) {
    status.textContent = message;
    status.className = "status" + (tone ? " " + tone : "");
  }

  const EMPTY_SETTINGS = { username: "", password: "", autoLoginEnabled: false };

  function chromeStorageAvailable() {
    return typeof chrome !== "undefined" && chrome.storage && chrome.storage.local;
  }

  function readSaved(callback) {
    if (!chromeStorageAvailable()) {
      callback(Object.assign({}, EMPTY_SETTINGS), new Error("chrome.storage unavailable"));
      return;
    }
    chrome.storage.local.get(EMPTY_SETTINGS, function (items) {
      const failure = chrome.runtime && chrome.runtime.lastError;
      callback(failure ? Object.assign({}, EMPTY_SETTINGS) : items, failure || null);
    });
  }

  function writeSaved(items, callback) {
    if (!chromeStorageAvailable()) {
      callback(new Error("chrome.storage unavailable"));
      return;
    }
    chrome.storage.local.set(items, function () {
      callback((chrome.runtime && chrome.runtime.lastError) || null);
    });
  }

  function load() {
    readSaved(function (items, failure) {
      if (failure) {
        setStatus("Could not read saved settings.", "error");
        return;
      }
      usernameInput.value = typeof items.username === "string" ? items.username : "";
      passwordInput.value = typeof items.password === "string" ? items.password : "";
      autoLoginInput.checked = items.autoLoginEnabled === true;
      setStatus(autoLoginInput.checked ? "Auto-login is on" : "Auto-login is off", "muted");
    });
  }

  togglePasswordButton.addEventListener("click", function () {
    const showing = passwordInput.type === "text";
    passwordInput.type = showing ? "password" : "text";
    togglePasswordButton.textContent = showing ? "Show" : "Hide";
    togglePasswordButton.setAttribute("aria-pressed", showing ? "false" : "true");
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    if (!chromeStorageAvailable()) {
      setStatus("Settings cannot be saved in this browser.", "error");
      return;
    }

    const username = usernameInput.value.trim();
    const password = passwordInput.value;
    const autoLoginEnabled = autoLoginInput.checked;
    usernameInput.value = username;
    saveButton.disabled = true;

    writeSaved(
      {
        username: username,
        password: password,
        autoLoginEnabled: autoLoginEnabled,
      },
      function (failure) {
        saveButton.disabled = false;
        if (failure) {
          setStatus("Could not save settings.", "error");
          return;
        }
        if (autoLoginEnabled && (!username || !password)) {
          setStatus("Saved. Enter a KSC ID and password before auto-login can run.", "warn");
          return;
        }
        setStatus("Saved", "ok");
      }
    );
  });

  load();
})();
