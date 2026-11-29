# KSC Booking Auto Login

Personal Chrome extension that signs you into the Jockey Club Kau Sai Chau booking portal the moment the login form is on screen. Credentials stay in `chrome.storage.local` on this browser profile. The extension is injected only on `https://booking.kscgolf.org.hk/*` and does nothing on the RedSo NoQ waiting room.

After you get through the queue, it fills Email / KSC ID and Password using the page’s React input setter, clicks **Log In** once, and then stops. A wrong password does not trigger another attempt. Leave the login page and come back (for example after you log out), or save an updated password in the popup, to arm a fresh attempt.

## Load it in Chrome

1. Open `chrome://extensions`.
2. Turn on **Developer mode**.
3. Click **Load unpacked** and select this folder.
4. Open the extension’s popup, enter your KSC ID or email and password, turn on **Auto-login enabled**, and click **Save**. Confirm the status says **Saved**. Then open `https://booking.kscgolf.org.hk/login` — after any NoQ wait, the form should submit itself once. Reload the extension from `chrome://extensions` if you change its files.

Anyone who can use this Chrome profile can open the popup and read the saved password. Use a profile you don’t share.
