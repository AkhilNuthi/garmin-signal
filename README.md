# Garmin Signal

**Your Garmin data, finally readable.** Signal turns what your Garmin watch records into a daily journal, training trends, recovery guidance and a walk around the Earth, and it runs entirely on your own computer.

- **Private:** your data is stored on your computer and never uploaded anywhere, unless you choose Claude for Ask Signal. GPS routes never leave your computer (the optional Explorer street map is loaded from OpenFreeMap).
- **Read-only:** Signal only reads from Garmin and never changes your account.
- **Free and open:** no account and no subscription.

## Install

**Requirements:** Windows 10/11, macOS or Linux, about 4 GB of free memory and 2 GB of disk (plus about 5 GB if you add the local AI model).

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
| **Today** | Readiness, steps, Body Battery, last night's sleep, intensity minutes, streaks, your latest session and last week's report. |
| **Journal** | A notebook-style month calendar with workouts, step goals, records and your own mood and notes for each day. |
| **Training** | Weekly volume by sport, training load, heart-rate zones, VO₂ max, personal records, heat & humidity and a searchable activity log. |
| **Recovery** | Nightly HRV against your normal range, sleep stages, resting heart rate, Body Battery and stress. |
| **Expedition** | Your lifetime steps as a walk around the Earth on a 3D globe, with milestones from your home city outward. |
| **Explorer** | Every ~2 km map tile your GPS routes have crossed: a glowing route heatmap, your biggest fully explored square, new ground per week and privacy zones. Routes stay on your computer; a street map is optional. |
| **Ask** | Ask your data questions in plain English ("How did I sleep last week vs the week before?"). Every number in an answer is checked against your data. |
| **Settings** | Garmin connection, sync schedule, AI assistants, weather, GPS routes, password, backups, forecasts and theme. |

Every number has a **Method** chip that explains how it's calculated and the science behind it ([full write-ups](docs/methodology/README.md)).

## Everyday use

- **New data** arrives automatically every day at the time you chose, as long as Signal is running. Press **Sync** in the top bar any time to fetch it now.
- **Signal keeps running** in the background and starts with Docker Desktop. To stop it, quit Docker Desktop.
- **Forecasts (beta):** turn on in **Settings** to predict tomorrow's recovery and when you'll reach your next step milestone. The models are trained on this computer from your own history. A forecast only appears once it clearly beats a simple guess, which usually takes a few months of data.

## AI features

Signal's AI runs on **your computer by default**, using [Ollama](https://ollama.com). Nothing about the model is in the cloud unless you choose it.

- **Ask Signal:** plain-English questions about your data. The model looks things up with read-only tools, and Signal checks that every number in the answer really came from your data before showing a **Numbers verified** badge.
- **Weekly report:** every Monday, a short note on last week (what went well, what to watch, what's next), written from your numbers and checked the same way. Without a model, Signal writes it from a template.
- **Use Signal from Claude and other AI assistants (MCP):** Settings → AI assistants gives you a one-line command to connect Claude Code or Claude Desktop to your data, read-only. See [docs/mcp.md](docs/mcp.md).
- **Weather context:** switch on in Settings to add heat and humidity to outdoor workouts and learn how much heat slows *you* down. Only your home city's location is sent to Open-Meteo.

**Setting up the local model:** install [Ollama](https://ollama.com/download) and run `ollama pull qwen3:8b` once (about 5 GB). Signal finds it automatically. Prefer Claude? Choose it in Settings → AI assistants and paste an API key; your questions and the numbers that answer them are then sent to Anthropic.

**Make the local model faster** (optional, recommended on a GPU): set two environment variables for Ollama itself, then restart Ollama. Flash attention and an 8-bit context cache roughly halve the memory the conversation needs, so more of the model fits on the graphics card. The bundled Docker Ollama (`--profile local-ai`) already has them.

- Windows (PowerShell): `setx OLLAMA_FLASH_ATTENTION 1` and `setx OLLAMA_KV_CACHE_TYPE q8_0`, then quit Ollama from the tray and start it again.
- macOS: `launchctl setenv OLLAMA_FLASH_ATTENTION 1` and `launchctl setenv OLLAMA_KV_CACHE_TYPE q8_0`, then restart the Ollama app.
- Linux (systemd): `sudo systemctl edit ollama`, add `Environment="OLLAMA_FLASH_ATTENTION=1"` and `Environment="OLLAMA_KV_CACHE_TYPE=q8_0"` under `[Service]`, then `sudo systemctl restart ollama`.

Rate answers with a thumbs up or down. A thumbs down with a comment lets you **try again with that hint**. Thumbs up teach Signal which lookups answered a kind of question well (never the answer itself); turn on **Settings → Learned examples** (below AI assistants) to use them for similar questions, and delete any you don't want there.

Settings → AI assistants shows how much of the model is on the GPU (for example "100% GPU"). The model stays loaded for 10 minutes after a question (`OLLAMA_KEEP_ALIVE` changes it), so the next answer is quick; choosing **Off** or **Free GPU memory now** releases the graphics card at once. Signal picks a context size and answer length for the model's size (`qwen3:4b`, `8b`, `14b`, …); `OLLAMA_NUM_CTX`, `OLLAMA_NUM_PREDICT`, `OLLAMA_TIMEOUT_S` and `OLLAMA_THINK` in `.env` override them.

**Which model for my computer?** `qwen3:8b` on an 8 GB NVIDIA GPU (85% correct on held-out evals, ~2.4 s per answer on an RTX 4060), `qwen3:14b` with 12–16 GB of VRAM (95% correct), and on a computer without a capable GPU either Claude (opt-in, fast) or `qwen3:4b` (90% correct with its thinking mode on, but about 30 s or more per answer). Benchmark, details and the memory arithmetic: [docs/HARDWARE.md](docs/HARDWARE.md).

How it works, and how the models are evaluated: [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md) · [backend/evals](backend/evals/README.md).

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

## License

Signal is free and open source under the [MIT License](LICENSE). It is an independent project, not affiliated with or endorsed by Garmin. Garmin and Garmin Connect are trademarks of Garmin Ltd.

Found a security problem? See [SECURITY.md](SECURITY.md).

---

Developers: see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for the architecture, running from source, configuration and CI, and [API_ENDPOINTS.md](API_ENDPOINTS.md) for the API.
