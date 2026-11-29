# KSC Booking Auto Login

Personal Chrome extension that signs you into the Jockey Club Kau Sai Chau booking portal the moment the login form is on screen. Credentials stay in `chrome.storage.local` on this browser profile. The extension is injected only on `https://booking.kscgolf.org.hk/*` and does nothing on the RedSo NoQ waiting room.

After you get through the queue, it fills Email / KSC ID and Password using the page’s React input setter, clicks **Log In** once, and then stops. A wrong password does not trigger another attempt. Leave the login page and come back (for example after you log out), or save an updated password in the popup, to arm a fresh attempt.

## Load it in Chrome

1. Open `chrome://extensions`.
2. Turn on **Developer mode**.
3. Click **Load unpacked** and select this folder.
4. Open the extension’s popup, enter your KSC ID or email and password, turn on **Auto-login enabled**, and click **Save**. Confirm the status says **Saved**. Then open `https://booking.kscgolf.org.hk/login` — after any NoQ wait, the form should submit itself once. Reload the extension from `chrome://extensions` if you change its files.

Anyone who can use this Chrome profile can open the popup and read the saved password. Use a profile you don’t share.

## Phase 2: macOS booking opener (your usual Chrome)

KSC releases bookings at **9:30 AM** and **5:00 PM Hong Kong time** each day. RedSo **NoQ** often appears around those openings.

**Default (recommended):** the launcher waits until ~**5 minutes before** each slot, then opens `https://booking.kscgolf.org.hk` in **your normal Google Chrome** (your cookies, your login session). The **extension above** auto-fills and submits **`/login` once** after you leave NoQ — same as using Chrome by hand, but timed.

1. Load the extension in **that** Chrome profile and save credentials in the popup (**Auto-login enabled**).
2. Run **`Start_KSC_Queue.command`** or **`Start_KSC_Queue_At_930am.command`** / **`Start_KSC_Queue_At_5pm.command`** (with `--wait` or the `_At_*` scripts).

**Legacy (optional):** `python ksc_launcher.py --patchright` uses an isolated empty Chrome profile and **`.env`** credentials instead of the extension. Use only if you want automated queue logging; it can hit “Unable to connect to internet” on the isolated profile.

### One-time setup (macOS)

1. Install [Google Chrome](https://www.google.com/chrome/) if it is not already installed.
2. In Terminal, `cd` to this repo folder.
3. Create and activate a virtual environment:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

4. Configure credentials in the **extension popup** (normal mode). For **`--patchright`** only: copy **`.env.example`** to **`.env`**.

5. Make the launcher executable (once):

   ```bash
   chmod +x Start_KSC_Queue.command
   ```

6. Double-click **`Start_KSC_Queue.command`** shortly before **9:30** or **17:00 HKT** (or run `python ksc_launcher.py` with `.venv` activated).

**Outside those windows** the site may skip NoQ and show `/login` immediately—that is expected. The launcher stays in quiet standby until the next rush window or until a NoQ page appears.

### Unattended run (e.g. 5:00 PM while you are away)

Do **not** leave an 11:00 AM run sitting until 5 PM — Chrome sessions go stale and the Mac may sleep.

Before you go out:

1. Quit any running launcher (**Ctrl+C** in its terminal) and close leftover KSC Chrome windows.
2. Start the 5 PM job (pick one):
   - **Finder:** open the `ksc-auto` folder and double-click **`Start_KSC_Queue_At_5pm.command`** (Terminal should open). Double-clicking **in Cursor** only opens the file — it does not run it.
   - **Terminal:** `open ~/ksc-auto/Start_KSC_Queue_At_5pm.command` or `cd ~/ksc-auto && ./Start_KSC_Queue_At_5pm.command`
   - Logs append to **`ksc-launcher.log`** in the repo.
3. Leave the **Mac plugged in**, **lid open** (or clamshell + display), **sleep disabled** for the afternoon if possible.
4. Leave the **terminal window open** until you are back.

The script sleeps until **~16:55 HKT**, opens booking in **your Chrome**, then the extension handles login after NoQ.

If `.venv` or `.env` is missing, the `.command` file prints setup steps and waits for Return so the window does not vanish.

### Hindsight report (queue speed & best position)

After a run, from the repo:

```bash
source .venv/bin/activate
python ksc_analyze_run.py
```

This reads **`ksc-launcher.log`**, **`ksc-run-summary.json`** / **`.txt`** (written during runs started with the latest launcher), and writes **`ksc-run-report.txt`** with your **lowest queue #**, **winner window**, and **timings** (Chrome → queue → login → booking).

Morning slot: **`Start_KSC_Queue_At_930am.command`** (same as 5 PM — waits until ~09:25 HKT).

**Schedule tomorrow’s 9:30 AM run (one time):**

```bash
open ~/ksc-auto/schedule_930am_tomorrow.command
```

That installs a **launchd** job for **tomorrow ~09:20** (Mac calendar time — set timezone to **Hong Kong**). Mac must be **awake** at that moment. Cancel with **`cancel_930am_schedule.command`**.

### Tests

- Extension (Node): `node --test test/extension.test.js`
- Launcher helpers (Python, no browser): `python -m unittest test.test_launcher`
