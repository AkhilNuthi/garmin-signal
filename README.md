# Garmin Signal

**Your Garmin data, finally readable.** Signal turns what your Garmin watch records into a daily journal, training trends, recovery guidance and a walk around the Earth, and it runs entirely on your own computer.

- **Private:** your data is stored on your computer and never uploaded anywhere.
- **Read-only:** Signal only reads from Garmin and never changes your account.
- **Free and open:** no account and no subscription.

## Install

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/), which is free. Install it, start it once, then paste one line:

**Windows**: open PowerShell and run

```powershell
irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.ps1 | iex
```

**Mac or Linux**: open Terminal and run

```sh
curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.sh | sh
```

Signal opens in your browser when it's ready, usually at <http://localhost:8000>. Bookmark that page.

## Set up (about five minutes)

The first time you open Signal, a short setup guides you through it:

1. **Connect Garmin.** Create a *Personal API key* on [Garmin Connect → Settings → Personal API Token](https://connect.garmin.com/app/settings/personalApiToken), then paste it into Signal. Signal checks the key with Garmin before saving it. Garmin shows the key only once, so keep a copy in a password manager.
2. **A few details.** Your timezone (filled in for you), when Signal should fetch new data each day, and, optionally, when you started wearing a Garmin. That date powers the Expedition.
3. **First sync.** Signal downloads up to two years of history with a progress bar. You can start exploring while it runs.

Want to look around first? Choose **Look around with demo data**. A made-up athlete fills every page, and you can connect your own account later from **Settings**.

## What you get

| Page | What it shows |
| --- | --- |
| **Today** | Readiness, steps, Body Battery, last night's sleep, intensity minutes, streaks and your latest session. |
| **Journal** | A notebook-style month calendar with workouts, step goals, records and your own mood and notes for each day. |
| **Training** | Weekly volume by sport, training load, heart-rate zones, VO₂ max, personal records and a searchable activity log. |
| **Recovery** | Nightly HRV against your normal range, sleep stages, resting heart rate, Body Battery and stress. |
| **Expedition** | Your lifetime steps as a walk around the Earth on a 3D globe, with milestones from your home city outward. |
| **Settings** | Garmin connection, sync schedule, password, backups, forecasts and theme. |

Every number has a **Method** chip that explains how it's calculated and the science behind it ([full write-ups](docs/methodology/README.md)).

## Everyday use

- **New data** arrives automatically every day at the time you chose, as long as Signal is running. Press **Sync** in the top bar any time to fetch it now.
- **Signal keeps running** in the background and starts with Docker Desktop. To stop it, quit Docker Desktop.
- **Forecasts (beta):** turn on in **Settings** to predict tomorrow's recovery and when you'll reach your next step milestone. The models are trained on this computer from your own history. A forecast only appears once it clearly beats a simple guess, which usually takes a few months of data.

## Updating

Signal tells you in the app when a new version is out. To update, run the install command again: your data and settings are kept.

## Backups

**Settings → Backup & updates → Download backup** saves a copy of all your data to a single file.

- **Restoring:** **Restore** brings a backup back on this or another computer.
- **Safety copy:** Signal keeps a copy of the current data before replacing it.
- **Garmin key:** backups never contain your Garmin key, so on a new computer you connect again after restoring.

## Password (optional)

Signal can only be opened from the computer it runs on, but anyone using that computer can open it. To lock it, set a password in **Settings → Password**.

**Forgot the password?** Open the Signal folder:

- Windows: `%LOCALAPPDATA%\GarminSignal`
- Mac/Linux: `~/.garmin-signal`

Add the line `SIGNAL_RESET_PASSWORD=1` to the `.env` file there and run the install command again. The password is removed and your data is untouched. Then delete that line again.

## Questions

**Does my data leave my computer?**
No. Signal talks to Garmin to download your own data, and to GitLab to check for new versions (you can turn that off in Settings). Setting a home city sends the city name you type, once, to OpenStreetMap to look up its boundaries. Nothing else is sent anywhere.

**Which watches work?**
Any Garmin device that syncs to Garmin Connect. What you see depends on what your watch records; for example, HRV needs a watch that measures it.

**Port 8000 is already used on my computer.**
The installer picks the next free port (8001–8010) and opens the right address for you.

**How do I uninstall?**
This removes Signal but **keeps your data**, in case you reinstall:

- Windows (PowerShell): `& ([scriptblock]::Create((irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.ps1)))`
- Mac/Linux: `curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.sh | sh`

To delete your data as well, add `-DeleteData` (Windows, after the closing `)` of `Create(...)`) or run the Mac/Linux script with `sh -s -- --delete-data`. In both cases you'll be asked to type `DELETE` to confirm.

**Something isn't working.**
Open an issue on [GitLab](https://gitlab.com/nuthi.bng43/garmin_dashboard/-/issues). Tell us what you did, what happened, and your Signal version (shown at the bottom of **Settings**). Never include your Garmin key.

---

Developers: see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the architecture, running from source, configuration and CI, and [API_ENDPOINTS.md](API_ENDPOINTS.md) for the API.
