# KSC Booking Auto Login

Personal Chrome extension and opener scripts for the Jockey Club Kau Sai Chau booking portal.

KSC releases tee times at 9:30 AM and 5:00 PM Hong Kong time each day, and the RedSo NoQ waiting room usually appears at those moments. The extension fills the portal's login form once per visit. Its background worker focuses the booking tab seconds before each release and clicks **New Booking** until the NoQ queue opens. Credentials live in `chrome.storage.local` in one Chrome profile. The extension never runs on NoQ pages.

## Load the extension in Chrome

1. Open `chrome://extensions`.
2. Turn on **Developer mode**.
3. Click **Load unpacked** and select this folder.
4. Click the extension's icon, enter your KSC ID or email and password, turn on **Auto-login enabled**, and click **Save**. Confirm the status says **Saved**.
5. Open `https://booking.kscgolf.org.hk/login`. After any NoQ wait, the form submits itself once.

Anyone who can use this Chrome profile can open the popup and read the saved password. Use a profile you don't share.

When you change the extension files, quit Chrome and open it again. The release click runs from the copy Chrome has loaded, so a reload on `chrome://extensions` alone can leave an old service worker in place.

## Open the site before a release

The scripts open `https://booking.kscgolf.org.hk` in the **dennis.kschong** Chrome profile, where the extension is installed. They use the system `python3`. There is no virtual environment, no `pip install`, and no `.env` file.

- Double-click **`Start_KSC_Queue.command`** to open the site now. Outside the release windows the portal often shows `/login` immediately, and the extension submits that form once.
- Double-click **`Start_KSC_Queue_At_930am.command`** or **`Start_KSC_Queue_At_5pm.command`** to sleep until about 5 minutes before the next release, then open the site. Both scripts run under `caffeinate` so the Mac stays awake, and they append to `ksc-launcher.log`.

Double-clicking a `.command` file in Cursor only opens the file. Run it from Finder, or with `open ~/ksc-auto/Start_KSC_Queue_At_5pm.command` in Terminal.

## Unattended run (for example 5:00 PM while you are out)

1. Quit any running launcher with **Ctrl+C** in its terminal. Do not leave a morning run sitting until the evening, because Chrome sessions go stale.
2. Start **`Start_KSC_Queue_At_5pm.command`** and leave its terminal window open.
3. Leave the Mac plugged in, the lid open, and sleep disabled for the afternoon.

## Schedule tomorrow's 9:30 AM run

Run `open ~/ksc-auto/schedule_930am_tomorrow.command` once. It installs a one-time **launchd** job for tomorrow at about 09:20, Mac calendar time, so set the system timezone to Hong Kong. The Mac must be awake at that moment, because launchd does not wake a sleeping Mac. Cancel with **`cancel_930am_schedule.command`**.

## Record queue timings

The extension reports each **New Booking** click and each arrival on the NoQ page to a local log server.

1. Before the release, run `python3 ksc_queue_log.py` in a second terminal. It listens on `127.0.0.1:8765` and appends to `ksc-queue-log.jsonl`.
2. After the run, run `python3 ksc_queue_log.py --report`. It prints how many seconds after 9:30 or 17:00 the first click and the queue page happened.

Run `python3 ksc_analyze_run.py` to write `ksc-run-report.txt` from `ksc-launcher.log` and `ksc-run-summary.json`.

## Tests

- Extension: `node --test test/extension.test.js`
- Launcher and queue log: `python3 -m unittest test.test_launcher`
