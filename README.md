# pyWatts

pyWatts is a desktop app for structured indoor cycling. It covers the whole way from planning your training to riding it on a smart trainer and seeing what it did for you:

- **Build workouts** from steady blocks, ramps, sprints and repeats, with power in % of FTP and cadence targets. Import and export Zwift `.zwo` files.
- **Ride in ERG mode** on any FTMS smart trainer over Bluetooth LE. Pause, skip or extend blocks and adjust the power while riding; sprints switch ERG off. Data fields and keyboard shortcuts are up to you.
- **Connect sensors**: heart rate strap and power meter (power meters are not yet tried on real hardware). On request the trainer is matched to the power meter.
- **Keep every ride**: charts of power, heart rate, cadence and speed, best power per ride, `.fit` export. Rides are saved while you ride, so a crash costs at most about the last 10 seconds.
- **Bring older rides**: import `.fit` files, folders and `.zip` archives, such as a Strava export. New rides **from Wahoo and Garmin** (Garmin is experimental) come by themselves. **Upload to Strava**, by hand or automatically. Runs, hikes, ski tours and other activities come along, and you can add activities by hand in History.
- **Follow your progress**: power curve, best power from 3 s to 60 min, fitness and form, load, hours and distance per day, week or month, and trends of FTP, weight and heart rate. Fitness, form and load can show all sports, some or one. Charts can be saved as images.
- **Plan your training** in a year, month or week calendar with indoor and outdoor units, which are matched with the rides you did.
- **Ask an AI coach** (optional, with Claude Code) that reads your rides, builds plans and workouts, and whose changes can be undone. It cannot control the trainer.
- **Share one computer**: each rider has their own data and logins, the workout library is shared.

There is no pyWatts account and no server: your data stays on your computer, unless you use Strava or the AI coach ([privacy](PRIVACY.md)). No trainer yet? Try everything with the simulated one (`--fake`). pyWatts has no video and no virtual world, and does not support ANT+.

> **Platform:** Windows 10/11, developed on Windows 11 with a Wahoo KICKR CORE 2. **Ubuntu 24.04 or newer is experimental**: it installs and runs there, but nobody has ridden with a real trainer yet. macOS is not supported.

New here? Follow the **[Quick Setup Guide](QuickSetupGuide.md)** for a step-by-step start.

## Install and run (Windows)

1. Download this repository (green **Code** button > **Download ZIP**, then unzip) or clone it.
2. Install Python 3.11 or newer from [python.org](https://www.python.org/downloads/) (tick "Add python.exe to PATH").
3. In PowerShell, inside the project folder:

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -e .
.venv\Scripts\pywatts --fake    # simulated trainer, separate database
.venv\Scripts\pywatts           # real trainer
```

## Install and run (Ubuntu, experimental)

Ubuntu 24.04 or newer; 22.04 has too old a Python.

1. Install the required packages:

```bash
sudo apt install git python3-venv libxcb-cursor0 libegl1 libxkbcommon-x11-0 bluez
```

2. Get the project, into a folder where it can stay: pyWatts runs from it.

```bash
git clone https://github.com/loelte/pyWatts.git ~/pyWatts
cd ~/pyWatts
```

Or download it (green **Code** button > **Download ZIP**), unzip it and open a terminal in the folder that contains `pyproject.toml`.

3. Install and start:

```bash
bash scripts/install_linux.sh    # for your user only, without sudo
.venv/bin/pywatts --fake         # simulated trainer, separate database
.venv/bin/pywatts                # real trainer, also in the menu
```

To update, run `git pull` in the project folder (or replace its files with a new download), then `bash scripts/install_linux.sh` again. If you moved the folder, delete `.venv` in it and run the script again.

`bash scripts/install_linux.sh --uninstall` removes the program and its menu entry and keeps your rides; delete the project folder yourself. Use separate copies of the project for Windows and Linux (also for WSL): a `.venv` works on one system only. Strava needs a keychain such as GNOME Keyring, which Ubuntu Desktop has.

## Options

Developers: install with `-e ".[dev]"` to get pytest and ruff.

Options: `--db PATH` (use another database file), `-v` (debug log).

Workouts are in their own file next to the database (`pywatts-library.db`), other riders in the folder `pywatts-riders`. To back up, close pyWatts and copy all of them.

## First ride

1. Profile: set your FTP, and max heart rate for heart rate colors.
2. Library: create a workout, or import a `.zwo`, and press Ride.
3. Ride: Connect, pick the trainer, pedal, Start.

## Several riders

- Click the name at the top of the sidebar to add, switch or remove riders. With two or more, pyWatts asks at startup who is riding.
- Rides, profile, plan, settings and the logins (Strava, Wahoo, Garmin) belong to one rider. The workout library is shared and everyone can edit it. There are no passwords.
- A new rider starts with your trainer and units, and should set their FTP first. The trainer reconnects after a switch.
- Strava, when several riders share a PC: each rider connects their own Strava account. Before connecting, press **Disconnect** on the Sync page if the previous login is still there, and **log out of strava.com in the browser**, otherwise the browser signs in the previous person's account and the ride would go to the wrong profile. Disconnecting removes only the current rider's login from the keychain.
- A removed rider's file is kept in `pywatts-riders/removed`; moving it back to `pywatts-riders` brings the rider back.

## Zones, progress, heart rate strap

- Five zones color workouts and the heart rate field: Z1 grey, Z2 blue, Z3 green, Z4 orange, Z5 red. Power limits are 55/75/90/105 % of FTP, heart rate limits 60/70/80/90 % of max (or of the reserve); both can be set by hand in Profile.
- Progress shows best power from 3 s to 60 min and logs weight, resting and max heart rate and FTP over time. Efforts never span a pause.
- Activities without power (runs, hikes, ski tours, rides without a power meter) get their training load from heart rate: an hour at your threshold heart rate (Profile; else 85 % of your heart rate reserve) counts 100. Activities added by hand use the heart rate or, without it, the effort you enter. The power curve stays cycling only.
- Sprint segments switch ERG off (simulated flat road): shift up and go all out. The trainer returns to ERG with the next block.
- Before a sprint and every block that reaches Z3, the ride page counts down the last 10 s of the block before it.
- Strap: put it on (moisten the contacts), then Ride > HR strap > Scan. Ridden with a Wahoo TRACKR; any strap with the standard Bluetooth heart rate service should work. It replaces the trainer's heart rate while it delivers data. Do not pair it in the system settings.

## Trainers and power meters

- Trainers: any with the Bluetooth standard FTMS and ERG. Ridden with a Wahoo KICKR CORE 2 only. Older trainers with protocols of their own (first KICKR and SNAP, older Tacx) are not supported; a firmware update often adds FTMS.
- Devices listed as "perhaps not controllable" announce only a power measurement. Some are trainers, most are power meters.
- Power meter: turn the cranks, then Ride > Power meter > Scan. Its power and cadence replace the trainer's in display and recording; if it stops sending, the trainer's values return and the ride goes on. Calibrate it in its maker's app. Not yet tried with a real one.
- Settings > Match the trainer to the power meter (off by default): corrects the ERG target by at most 20 % or 50 W, slowly, so that the power meter shows the planned power. The target in the plan and the recording stays as planned. If the trainer itself is linked to a power meter, switch that off in its maker's app, otherwise two controllers work against each other.

## Strava and older rides

- Strava needs a subscription and your own API app: create one at strava.com/settings/api with callback domain `localhost`, then enter its client ID and secret on the Sync page. They and the login are kept in the system keychain (Windows Credential Manager), not in the database. Each database (`--db`) has its own login.
- History > Upload to Strava sends one ride. Automatic upload of completed rides is off until you enable it on the Sync page. Strava's default visibility applies. Rides are titled `<workout> with pyWatts`; imported rides keep their name.
- Sync > Import rides reads `.fit`, `.fit.gz`, folders and `.zip` archives (all sports) and skips activities it already knows. Uploads and imports wait while you ride.
- Wahoo and Garmin, see below, deliver new rides by themselves.
- Zwift files: `%LOCALAPPDATA%\Zwift\Activities` or `Documents\Zwift\Activities`, or download them from zwift.com.
- The best way to import the full history at once is requesting an export of your strava archive on: https://www.strava.com/athlete/download_my_account

## Rides from Wahoo and Garmin

Once connected on the Sync page, pyWatts looks for new activities a few seconds after every start and imports them (the last 90 days after connecting; **Fetch everything** gets all). Rides already in the history are recognised, deleted ones stay away, and nothing is fetched while you ride. Fetched rides are not uploaded to Strava automatically. See [PRIVACY.md](PRIVACY.md).

- **Wahoo** needs an API app of your own that Wahoo approved: create it at [developers.wahooligan.com](https://developers.wahooligan.com) with `Confidential: No`, the redirect `https://localhost:8723/callback` and the scopes `user_read` and `workouts_read` switched on (if one is missing, Wahoo shows "invalid scope" at login), then enter its client ID. After the login the browser shows a page that cannot be loaded: copy its full address into pyWatts. Sandbox apps may send 25 requests in 5 minutes and 250 per day, so many rides arrive in portions. Wahoo does not pass on rides recorded by other apps. Check the account first: `python scripts/wahoo_spike.py`.
- **Garmin** (experimental, never tried with a real account) needs a personal API key: [create it in Garmin Connect](https://connect.garmin.com/app/settings/personalApiToken), valid for at most a year. Garmin allows it only for tools you run for yourself; never give it to anybody. If you have a Garmin account, please report the output of `python scripts/garmin_spike.py`, which shows no keys and no ride contents.
- The AI coach does not see rides fetched from Wahoo or Garmin until you allow it for that service on the Sync page. Until then its totals are incomplete, and it is told so.

## Training plan and AI coach

- Training Plan shows a year, month or week. Planned indoor units are light blue, outdoor units dark blue, finished ones green, missed ones red. Click a unit to open it, double-click a day to add one, drag to move.
- Rides started from a unit are linked to it. Other rides and imports are linked if the day and the duration or load (within 30 %) fit only one unit; links can be changed by hand.
- The AI coach runs in the terminal beside the calendar. Install [Claude Code](https://code.claude.com/docs), run `claude` once to log in, then press Start. Press Enter to send, Shift+Enter for a new line.
- The coach sees rides, power, heart rate, name, age, weight and other profile data, which go to its provider. It can create and change plans, units and its own workouts. It cannot change your own workouts (it copies them), rides, profile or FTP, and has no access to the trainer, files or the command line. Changes lists what it did, with Undo.
- Settings can name another program that supports MCP. That one keeps its own tools, e.g. file access, and must pass the variables `PYWATTS_COACH_PIPE` and `PYWATTS_COACH_TOKEN` on to its MCP servers.

## Before connecting: free the trainer

A trainer accepts several Bluetooth connections, but only **one app may control it**.

- Fully close the Wahoo app, Zwift, TrainerRoad, Rouvy, etc. on every phone, tablet and PC. On phones, swipe the app away or turn Bluetooth off.
- Disconnect the trainer from bike computers.
- Do **not** pair the trainer in the Bluetooth settings of Windows or Ubuntu. If you already did, remove it there.
- If control is still refused, unplug the trainer for 10 seconds.

## Hardware check

With Bluetooth on and the trainer awake (pedal a few turns):

```powershell
.venv\Scripts\python scripts\ble_spike.py
```

It scans, connects, reads features, requests control, sets 150 W, prints telemetry for 30 s and stops. Options: `--addr`, `--watts`, `--seconds`. On Ubuntu: `.venv/bin/python scripts/ble_spike.py`.

Your trainer, strap or power meter does not work as it should? `ble_spike.py --report` controls nothing and prints what the devices around you offer and send, with addresses and serial numbers in names masked. Please attach it to your report.

Please report back:

1. The complete console output, including every `[OK]` / `[FAIL]` line and any traceback.
2. Whether the resistance changed to about 150 W, and after how many seconds.
3. Whether cadence, speed and heart rate show values or stay empty.
4. Whether resistance was released at the end.
5. Trainer model, firmware version, version of Windows or Ubuntu, and other apps running.

Still to be checked on Ubuntu with real devices:

- [ ] `ble_spike.py` passes
- [ ] trainer, strap and power meter connect, also one right after the other
- [ ] strap switched off and on again during a ride: the trainer keeps its target
- [ ] trainer unplugged and plugged in again during a ride: paused, reconnects, resumes
- [ ] `kill <process id>` during a ride: resistance is released and the ride is saved
- [ ] `kill -9 <process id>` during a ride (no resistance is released!), then start again: the trainer is found and connects

Device addresses in the output identify your hardware; mask them if you post it publicly.

## macOS

Not supported and never tried.

## Development

```powershell
.venv\Scripts\python -m pytest
.venv\Scripts\python -m ruff check .
```

Architecture and conventions: see [CLAUDE.md](CLAUDE.md).

## License

[MIT](LICENSE), © 2026 loelte.
