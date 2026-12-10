# Garmin Signal

**Your Garmin data, finally readable, and you can ask it questions.** Signal turns what your watch records into a daily dashboard, a journal, training and recovery trends, a map of everywhere you've been and a walk around the Earth. It runs entirely on your own computer, including the AI.

![Signal's Today page with the demo athlete](docs/images/today.png)

- **Private:** your data stays on your computer. The AI runs locally by default.
- **Read-only:** Signal only reads from Garmin and never changes your account.
- **Free and open source** (MIT). No account, no subscription.
- **Try it without a watch:** a demo athlete fills every page.

## Contents

- [Quick start](#quick-start) · [Run from source](#run-from-source) · [What you get](#what-you-get) · [Ask Signal and the AI](#ask-signal-and-the-ai) · [Everyday use](#everyday-use) · [FAQ](#faq) · [For developers](#for-developers)

## Quick start

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) (free). Install it and start it once. You also need about 4 GB of free memory and 2 GB of disk, plus about 5 GB if you add the local AI model.

**1. Install.** Paste one line.

Windows (PowerShell):

```powershell
irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.ps1 | iex
```

macOS or Linux (Terminal):

```sh
curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/install.sh | sh
```

**2. Open Signal.** It opens in your browser when it's ready, usually at <http://localhost:8000>. Bookmark that page.

**3. Connect Garmin, or look around first.** The first time, a short setup (about five minutes) walks you through it:

1. Create a *Personal API key* on [Garmin Connect → Settings → Personal API Token](https://connect.garmin.com/app/settings/personalApiToken) and paste it in. Garmin shows the key only once, so keep a copy in a password manager.
2. Confirm your timezone and the time of day to fetch new data.
3. Signal downloads up to two years of history with a progress bar. You can start exploring while it runs.

Or choose **Look around with demo data** and connect later from **Settings**.

**4. Optional: turn on the local AI.** Install [Ollama](https://ollama.com/download), then get a model:

- **Compact (default, no GPU needed):** `signal-ask:0.1`, about 300 MB. It isn't on a model registry yet, so build it with the garmin-signal-ml repo (`ask_model/README.md`): one fine-tuning run and one export command.
- **Large (8 GB GPU):** `ollama pull qwen3:8b`, then pick **Large** in Settings → AI assistants. It also answers general questions in its own words.

Signal finds the model automatically. See [which model suits your computer](#which-model-for-my-computer).

## Run from source

For developers. You need Python 3.12, Node 22 and Git.

```sh
git clone https://gitlab.com/nuthi.bng43/garmin_dashboard.git
cd garmin_dashboard
```

**Backend** (terminal 1):

```sh
cd backend
python -m venv .venv
# Windows:      .venv\Scripts\activate
# macOS/Linux:  source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --port 8000
```

**Frontend** (terminal 2):

```sh
cd frontend
npm install
npm run dev
```

Open <http://127.0.0.1:5173>. The dev server forwards `/api` to the backend on port 8000. Set `SIGNAL_API_URL` if your backend runs elsewhere. A `backend/.env` is optional: copy `backend/.env.example`.

**Tests:**

```sh
cd backend  && python -m pytest -q && python -m ruff check app tests evals scripts
cd frontend && npm test && npm run lint && npm run build
```

**Or build and run the Docker image from source:** `docker compose up -d --build` (from the repo root).

## What you get

| Page | What it shows |
| --- | --- |
| **Today** | Readiness, steps, Body Battery, last night's sleep, intensity minutes, streaks, your latest session and last week's report. |
| **Journal** | A month calendar with workouts, sleep, step goals and your own mood, tags and notes for each day. |
| **Training** | Weekly volume by sport, training load, heart-rate zones, VO₂ max, personal records, heat and humidity, and an activity log. |
| **Recovery** | Nightly HRV against your normal range, sleep stages, resting heart rate, Body Battery and stress. |
| **Expedition** | Your lifetime steps as a walk around the Earth on a 3D globe, with milestones from your home city outward. |
| **Explorer** | Every ~2 km map square your GPS routes have crossed: a route heatmap, your biggest fully explored square, a replay of squares unlocking over time, the next squares to target, personal records on the map, a year/month filter and privacy zones. |
| **Ask** | Ask your data questions in plain English. Every number in an answer is checked against your data. |
| **Settings** | Garmin connection, sync schedule, AI assistants, weather, password, backups, forecasts and theme. |

Every number has a **Method** chip explaining how it's calculated and the research behind it ([full write-ups](docs/methodology/README.md)).

<table>
<tr>
<td><img src="docs/images/ask.png" alt="Ask Signal answering a question with verified numbers"></td>
<td><img src="docs/images/explorer.png" alt="Explorer map with explored squares and the unlock replay"></td>
</tr>
<tr>
<td><img src="docs/images/journal.png" alt="Journal month calendar"></td>
<td><img src="docs/images/expedition.png" alt="Expedition globe and milestones"></td>
</tr>
</table>

**Privacy zones** (Explorer): draw a circle around home or work. Route lines inside it are cut from the heatmap, tracks and previews, and map squares inside are hidden, so a screenshot doesn't show where you start and finish. AI tools never receive GPS coordinates.

## Ask Signal and the AI

- **Ask questions in plain English**, like "How did I sleep last week compared with the week before?" The model looks things up with read-only tools and never does the maths itself. Signal checks that every number in the answer came from your data, then shows **Numbers verified**. General questions ("what is HRV?") are answered too, and labelled as general knowledge.
- **Follow-ups and feedback:** each answer suggests follow-up questions. Rate answers with a thumbs up or down; a thumbs down with a comment lets you **try again with that hint**.
- **Weekly report:** every Monday, a short note on last week, written from your numbers and checked the same way.
- **Use Signal from Claude (MCP):** Settings → AI assistants gives you one command to connect Claude Code, Claude Desktop or any MCP client to your data, read-only and behind a token. See [docs/mcp.md](docs/mcp.md).
- **Local by default:** the model runs on your computer through [Ollama](https://ollama.com). You can choose Claude instead in Settings; your questions and the numbers that answer them are then sent to Anthropic, and every answer says so.
- **Free up memory:** Settings → AI assistants → **Off** or **Free GPU memory now** unloads the model at once. Otherwise it unloads after 10 idle minutes.

### Which model for my computer?

Measured on held-out questions ([full benchmark](docs/HARDWARE.md)):

| Your computer | Model | Correct | Time per answer |
| --- | --- | --- | --- |
| Any computer, no GPU needed | `signal-ask:0.1` (default, ~300 MB) | 96% | ~0.5 s on a CPU |
| NVIDIA GPU with 8 GB (e.g. RTX 4060) | `qwen3:8b` (Large) | 85% | ~2.4 s |
| NVIDIA GPU with 12–16 GB | `qwen3:14b` | 95% | a few seconds (estimate) |
| No capable GPU (16 GB RAM) | Claude (opt-in), or `qwen3:4b` | 90% for 4b | 4b: ~27 s on a GPU, a minute or more on a CPU |

**Faster on a GPU:** turn on flash attention and an 8-bit context cache for Ollama, then restart Ollama.

- Windows (PowerShell): `setx OLLAMA_FLASH_ATTENTION 1` and `setx OLLAMA_KV_CACHE_TYPE q8_0`
- macOS: `launchctl setenv OLLAMA_FLASH_ATTENTION 1` and `launchctl setenv OLLAMA_KV_CACHE_TYPE q8_0`
- Linux (systemd): `sudo systemctl edit ollama`, add `Environment="OLLAMA_FLASH_ATTENTION=1"` and `Environment="OLLAMA_KV_CACHE_TYPE=q8_0"` under `[Service]`, then `sudo systemctl restart ollama`

How it works, how it's evaluated, and the production checklist: [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md) · [backend/evals](backend/evals/README.md).

## Everyday use

- **New data** arrives automatically every day at the time you chose, while Signal is running. Press **Sync** in the top bar to fetch it now.
- **Signal keeps running** in the background and starts with Docker Desktop. To stop it, quit Docker Desktop.
- **Updating:** Signal tells you when a new version is out. Run the install command again; your data and settings are kept.
- **Backups:** **Settings → Backup & updates → Download backup** saves everything to one file, and **Restore** brings it back on any computer. Backups never contain your Garmin key.
- **Password (optional):** Signal only opens on the computer it runs on, but anyone using that computer can open it. Set a password in **Settings → Password**.
- **Forecasts (beta):** turn on in **Settings** to predict tomorrow's recovery and your next step milestone, trained on this computer from your own history. A forecast only appears once it clearly beats a simple guess.
- **Weather (optional):** adds heat and humidity to outdoor workouts and learns how much heat slows *you* down. Only your home city's location is sent to Open-Meteo.

## FAQ

**Does my data leave my computer?**
No. Signal talks to Garmin to download your own data, and to GitLab to check for new versions (you can turn that off in Settings). Setting a home city sends the name you type, once, to OpenStreetMap. Choosing Claude for Ask sends your questions and the numbers that answer them to Anthropic. Nothing else is sent anywhere.

**Which watches work?**
Any Garmin device that syncs to Garmin Connect. What you see depends on what your watch records; HRV, for example, needs a watch that measures it.

**Port 8000 is already used.**
The installer picks the next free port (8001–8010) and opens the right address.

**I forgot the password.**
Open the Signal folder (Windows: `%LOCALAPPDATA%\GarminSignal`, macOS/Linux: `~/.garmin-signal`), add the line `SIGNAL_RESET_PASSWORD=1` to the `.env` file and run the install command again. The password is removed and your data is untouched. Then delete that line.

**How do I uninstall?**
This removes Signal but **keeps your data**:

- Windows (PowerShell): `& ([scriptblock]::Create((irm https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.ps1)))`
- macOS/Linux: `curl -fsSL https://gitlab.com/nuthi.bng43/garmin_dashboard/-/raw/main/install/uninstall.sh | sh`

To delete your data as well, add `-DeleteData` (Windows, after the closing `)` of `Create(...)`) or run the macOS/Linux script with `sh -s -- --delete-data`. You'll be asked to type `DELETE` to confirm.

**Something isn't working.**
Open an issue on [GitLab](https://gitlab.com/nuthi.bng43/garmin_dashboard/-/issues) with what you did, what happened and your Signal version (at the bottom of **Settings**). Never include your Garmin key.

## For developers

- [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md): architecture, configuration, Docker and CI
- [API_ENDPOINTS.md](API_ENDPOINTS.md): the HTTP API
- [docs/AI_ARCHITECTURE.md](docs/AI_ARCHITECTURE.md): the agent, grounding, evals, speed and the production-readiness checklist
- [docs/HARDWARE.md](docs/HARDWARE.md): model benchmark and memory arithmetic
- [docs/mcp.md](docs/mcp.md): the MCP server and its tools
- [CHANGELOG.md](CHANGELOG.md)

The source lives on [GitLab](https://gitlab.com/nuthi.bng43/garmin_dashboard), where CI runs and the Docker image is published (`registry.gitlab.com/nuthi.bng43/garmin_dashboard`).

## License

Free and open source under the [MIT License](LICENSE). Signal is an independent project, not affiliated with or endorsed by Garmin. Garmin and Garmin Connect are trademarks of Garmin Ltd. Found a security problem? See [SECURITY.md](SECURITY.md).
