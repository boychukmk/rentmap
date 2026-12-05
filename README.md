# 🗺️ rentmap — your Facebook rental groups, on a map

**🌐 [Website & one-line install → boychukmk.github.io/rentmap](https://boychukmk.github.io/rentmap/)**

Add the Facebook groups you follow, press **“last 24 hours”**, and rentmap collects the rental listings, reads the price and address, and pins them on a map. You can filter by price, mark favourites, and keep notes.

**It all runs on your own computer.** No accounts, no cloud, no tracking, and the app never sees your Facebook password.

![The map](docs/assets/map.jpg)
<sub>Screenshot with made-up demo data.</sub>

- [Quick start](#quick-start-5-minutes) · [Using it](#using-it) · [Is it safe?](#is-it-safe--verify-it-yourself) · [Troubleshooting](#troubleshooting) · [FAQ](#faq) · [For developers](#for-developers)

> ⚠️ **Please read — use it responsibly, for yourself only.** Facebook’s terms forbid automated data collection, and constant automated browsing can be flagged as a bot, which may get your account restricted or blocked.
> - **Do:** check a few times a day, for the recent period only (24 h – 3 days), like a person opening the groups; use your own account, only groups you really belong to, for the one city where you are looking.
> - **Don’t:** run it around the clock, over huge periods or on many groups at once; and don’t use it as a search service, a listings site or a tool for many cities or for other people (for example as a realtor or agency collecting listings for clients).
> - You use it at your own risk.

---

## Quick start (5 minutes)

### Step 1 — Paste one line

Open the **[landing page](https://boychukmk.github.io/rentmap/#install)** and click **Copy**, or copy it from here:

| Your system | Open | Paste and press Enter |
|---|---|---|
| **macOS** | Terminal (`⌘ Space` → “Terminal”) | `curl -fsSL https://github.com/boychukmk/rentmap/releases/latest/download/install.sh \| bash` |
| **Windows** | PowerShell (`Win R` → `powershell`) | `powershell -ExecutionPolicy Bypass -c "irm https://github.com/boychukmk/rentmap/releases/latest/download/install.ps1 \| iex"` |
| **Linux** | a terminal | `curl -fsSL https://github.com/boychukmk/rentmap/releases/latest/download/install.sh \| bash` |

You do **not** need to install Python: the installer sets up [uv](https://docs.astral.sh/uv/), which brings its own. It installs rentmap from this repository, puts a **rentmap** icon on your Desktop, and opens **http://127.0.0.1:8000** in your browser (about a minute the first time). The scripts are short and readable: [`install.sh`](docs/install.sh), [`install.ps1`](docs/install.ps1).

Next time, double-click the Desktop icon. To update, run the line again. Keep the terminal window open while you use the app; close it (or press `Ctrl+C`) to stop.

*Manual way:* clone the repo, `pip install .`, then run `rentmap` (Python 3.9+).


---

## Using it

### 0. Choose your city
On first start a welcome window asks where you are looking. Press **Use my location** (your browser asks permission) or type a city and pick it from the list. Change it any time by clicking the title at the top of the sidebar. Only the text you type, or your location rounded to ~1 km, is sent to OpenStreetMap to find the city.

### 1. Add your Facebook groups
Click **⚙ Settings**. Under **Facebook groups**, paste the link of each group you are a member of (like `https://www.facebook.com/groups/123456789`) and click **Add**. 

![Settings](docs/assets/settings.jpg)

### 2. Log in to Facebook (once)
Click **Log in to Facebook**. A normal browser window opens on facebook.com. **Type your login there yourself** (two-factor included). The window closes by itself when you’re in, and the app shows **“Facebook: logged in”**.

The first time, the app downloads its own browser (Chromium, ~150 MB). That’s normal and happens once.

### 3. Collect listings
Press **24 h**, **3 days** or **5 days** — or type any number of hours and press ▶. A progress panel shows what’s happening and has a **Stop** button. When it finishes, listings appear on the map.

> 💡 Start with **one group** and **24 h** the first time, to see how it behaves.

### 4. Work with the results
- **Photos:** while scraping, the photos of each listing are copied to `~/.rentmap/photos/` (Facebook’s links expire). They appear as a thumbnail in the list and a strip in the pin’s popup; click one to view it full-screen. If Facebook hides part of an album behind a “+N” tile, the popup shows a link to the rest on Facebook.
- **Map styles:** the layers button (top right of the map) switches between Light, Dark, Standard, Satellite and Terrain. Light/Dark follow your system theme until you choose one; the choice is remembered.
- **Pins** are coloured by price (green → cheap, red → expensive) until you set a status; then the colour is the status: purple favourite, blue contacted, teal viewing booked, indigo viewed, pink contract, black rejected, grey already rented (see the legend). A **dashed outline** means “approximate location”.
- Click a listing (or its pin) to open its details on the right: photos, price, dates and links. Set a **status** (new, ★ favourite, contacted, viewing booked, viewed, contract, rejected, already rented) and book a **viewing date and time** and write your own **notes**. Re-running a scan **never** erases these.
- Use the sliders and search box to filter. **Settings → Export JSON** saves everything.

---

## Any country, any language

Set **City** and **Country code** in Settings and rentmap picks the right vocabulary by itself:
the words for "for rent / wanted / for sale", utilities, deposit, agency fee, parking, rooms, dates and
street types, plus the local currency and its number format (`1.200,50`, `1 200`, `1,200`, `5.000.000`, `250 000 Ft`, `85,000円`).
The price colours on the map and the price slider adapt to the currency too.

33 languages are built in (English, German, French, Spanish, Portuguese, Italian, Dutch, Polish, Czech, Slovak,
Hungarian, Romanian, Bulgarian, Croatian/Serbian/Bosnian, Slovenian, Greek, Turkish, Swedish, Danish, Norwegian,
Finnish, Lithuanian, Latvian, Estonian, Ukrainian, Russian, Arabic, Hebrew, Chinese, Japanese, Korean,
Vietnamese, Indonesian) and about 70 countries. English is always included, and in Europe Ukrainian and Russian
too. Change **Post languages** from `auto` to `all` or a list such as `de,fr,en` if your group mixes languages.

**Add or improve a language** — it is one dictionary entry, no code needed:
open [`rentmap/parsers/langs.py`](rentmap/parsers/langs.py), copy a similar language, translate the word lists,
add the country in `COUNTRIES` ([`lexicon.py`](rentmap/parsers/lexicon.py)), put one real sample post in
`tests/test_languages.py` and run `pytest`. Pull requests with new languages are very welcome.

## Optional extras

- **Use my own Chrome** (already logged in to Facebook): run `rentmap chrome` (or start Chrome with `--remote-debugging-port=9222`), log in to Facebook in that window once, and the app works inside it. See *Settings → Advanced: browser*.
- **Better reading of messy posts (AI parser):** *Settings → Listing parsing → LLM*. Pick **Ollama** to keep everything local, or Anthropic/OpenAI with your own key. ⚠ Cloud providers receive the post text, and the app tells you so. The default rule-based parser needs nothing and works offline.
- **From the terminal / cron:** `rentmap groups add <url>`, `rentmap login`, `rentmap scrape --days 5`.

---

## Is it safe? — verify it yourself

You shouldn’t have to trust a stranger’s claim, so the project makes it easy to check.

**Where your data goes**

| What | Where |
|---|---|
| Facebook password | Never stored, never seen. You type it into a real browser window. |
| Login session, listings, notes | Only the folder `~/.rentmap/` on your computer (Windows: `C:\Users\<you>\.rentmap`). Delete it and everything is gone. |
| Address text + city | OpenStreetMap’s free geocoder, to find map positions (cached). Nothing else. |
| Map pictures | OpenStreetMap tile servers, like any web map. |
| Post text | Stays local, unless **you** enable a cloud AI parser (off by default). |
| Analytics / telemetry / ads | None. |

**Check it:**

1. **Run the built-in audit** — lists *every* server the code can contact and fails on `eval`, `exec`, `pickle`, shell commands, or raw sockets:
   ```bash
   python scripts/audit.py
   ```
   The same audit runs in CI on every change (and as a test), so new code can’t slip in unnoticed.
2. **Watch the live connections** while the app runs: `lsof -i -P -n | grep -i python` (macOS/Linux) or `Get-NetTCPConnection | Where State -eq Established` (Windows PowerShell). You should only see your own machine, OpenStreetMap and Facebook.
3. **Read the three files that matter** (a few hundred lines in total): `rentmap/scraper/browser.py` (login and browser), `rentmap/geocode.py` (the only code that sends anything out), `rentmap/server.py` (listens on `127.0.0.1` only and rejects requests from other websites).
4. **Small footprint:** 4 dependencies (FastAPI, Uvicorn, Playwright, httpx), one bundled library (Leaflet, checksums in [`rentmap/web/vendor/README.md`](rentmap/web/vendor/README.md)), no compiled binaries, MIT licence.

Found a security problem? See [SECURITY.md](SECURITY.md).

**What it does *not* do:** post, comment, like or message anyone; bypass logins; read private groups you are not a member of; collect other people’s profiles; send data to any server of ours (there isn’t one).

---

## Statistics (for the maintainer)

- **Installs:** the installers are release files, so GitHub counts every download: `gh api repos/boychukmk/rentmap/releases --jq '.[].assets[] | "\(.name): \(.download_count)"'`. Publish or refresh them with `scripts/release.sh vX.Y.Z`.
- **Repository views, clones, referrers (last 14 days):** GitHub → *Insights → Traffic*.
- **Landing-page visits and “Copy” clicks:** optional [GoatCounter](https://www.goatcounter.com) (no cookies, no personal data). Set `GC` in `docs/index.html` to your site name to switch it on. The app itself never reports anything.

---

## Troubleshooting

| Symptom | What to do |
|---|---|
| “Python 3.9 or newer is required” | Install Python from python.org (Windows: tick *Add to PATH*), then start again. |
| Page doesn’t open | Open **http://127.0.0.1:8000** manually. If the port is busy: `rentmap serve --port 9000`. |
| **“Log in” window never appears** | Wait for the one-time browser download (~150 MB). Or run `rentmap install-browser` first. |
| “Facebook: not logged in” after logging in | Finish any 2FA / “is this you?” prompts in the window and wait until it closes by itself. |
| “Facebook asks for verification (checkpoint)” | Open Facebook in your normal browser, complete the check, wait a few hours, retry with a shorter period. |
| Scan finds **0 posts** | You may not be a member of that group, or Facebook changed its layout. Open an issue and include the progress log. |
| Pins missing for some listings | The post had no usable address. They still appear in the list (“no pin”); click through to the post. |
| Wrong price / address | Parsing free text isn’t perfect. Click through to the original post, or try the AI parser. |
| Start over completely | Delete the app folder and `~/.rentmap/`. Nothing is installed system-wide. |

---

## FAQ

**Do I need to be technical?** No. Install Python once, double-click the start file, and follow the steps above.

**Can it read my Facebook password?** No. Login happens on facebook.com in a normal browser window. The app only keeps the resulting session in a local folder, like Chrome does. **Settings → Log out & delete session** erases it.

**Does it work in my country?** Yes: pick your city and country code. Street + number lookups work anywhere. Adding district names for your city in `rentmap/parsers/cities.py` improves results for vaguer posts.

**Which languages do posts need to be in?** 33 languages are built in and chosen from your country (see *Any country, any language* above).

**Why Python files and not a ready-made app?** So you can read exactly what runs. A few hundred lines you can audit are easier to trust than an opaque binary.

---

## For developers

```bash
pip install -e ".[dev]" && python -m playwright install chromium
python -m pytest -q            # includes real-browser integration tests on an HTML fixture
python scripts/audit.py        # transparency audit
```

```
rentmap/
  config.py db.py groups.py geocode.py pipeline.py jobs.py server.py cli.py
  parsers/   rules.py (SK/CZ/UK/RU/EN), llm.py, cities.py
  scraper/   browser.py (session, CDP), group.py (scrolling), extract.py (Facebook selectors), timeparse.py
  web/       index.html app.js style.css vendor/ (Leaflet)
docs/        landing page (static, loads nothing from third parties)
scripts/     audit.py
tests/
```

**When Facebook changes its markup**, only `scraper/extract.py` needs fixing; check it against `tests/fixtures/group_feed.html`.

**Landing page:** `docs/index.html` is a single static file. Enable *Settings → Pages → Deploy from branch → `/docs`*.

<details><summary>Legacy import format</summary>

```json
{"addr":"Lipová, Centrum","type":"2-izb., 58 m²","total":1000,
 "price":"1000 € vrát. energií","from":"1.12.2026","note":"Bez RK",
 "g":"<group id>","p":"<post id>","ll":[48.14196,17.11391],"approx":false}
```
`total` is the full monthly amount including utilities, or `null`. `ll` is `[lat, lng]`. Import with `rentmap import file.json`.
</details>

## License

MIT — see [LICENSE](LICENSE). Not affiliated with or endorsed by Meta/Facebook.
