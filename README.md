# RUB Faculty Connect — AFM 2027 Dashboard

A dashboard for the Annual Faculty Meet (AFM) 2027 at Sherubtse College, Royal University of Bhutan. It supports participant registration data exploration, faculty networking, collaborator matching, interest discovery, and networking passport activities.

## Run it
# RUB Faculty Connect — AFM 2027 dashboard (registration data)

## Run it
```bash
source /Users/pnamgay/PythonEnvs/vafm/bin/activate     # your venv
cd faculty_connect_registration
python3 -m pip install -r requirements.txt
python3 -m streamlit run app.py
```
`.streamlit/config.toml` turns off Streamlit's file watcher (avoids the macOS "Too many open files" error).
After editing code, press **R** in the browser to reload.

## Pages
- **Overview** – who registered
- **Find collaborators** – for attendees:
  - *Match me*: pick your name, get 2-10 colleagues with the reasons, a **Mutual** badge, and one-click **Email / WhatsApp** introductions with a polite message already written
  - *Find an expert*: pick a skill (e.g. Grant writing) and see who offers it, most experienced first
  - *My shortlist*: save people with ☆ and download their contacts as **Excel or PDF** (with a notes column; kept only while the page is open)
  - *Directory*: searchable, filter by college, participant type and programme role (speakers, panelists...)
- **Explore interests** – *Browse by interest* (who lists it, what goes with it), *Search a topic*, *Interest map*
- **Networking passport** – every person has a **QR code** (and a short code under it as a backup). Two colleagues meet and one scans
  the other's QR: **both** passports get a stamp. Download the passport sheet (stamps + badges) as **PDF or JPEG**. A page of college stamps, badges (Skill swap, Interest twin, Across fields,
  Speaker spotter...) and a level (Newcomer → Ambassador). Stamps are saved as pairs of registration IDs (no names) in
  `passport.db`, or in a Google Sheet tab if `[passport] sheet_id` is set.
- **Skills landscape** – supply vs demand, offers, activities by college
- **Registrations** – when people registered

Sidebar filters apply to Overview, Skills and Registrations. The two attendee pages always use everyone in the directory pool.

## Data sources (sidebar)
- **Synthetic sample** – `AFM_2027_simulated_participants_600.csv` in this folder (simulated data)
- **Google Sheet (live)** – appears once `.streamlit/secrets.toml` exists (`python3 make_secrets.py KEY.json "SHEET_URL" "tab name"`)

## How the registration columns are used
| Dashboard field | Export column |
|---|---|
| offers / needs | `Can offer (areas)` / `Looking for (areas)` (the empty `I can offer` / `I am looking for` are ignored) |
| interests, engagement | `My interests`, `I would be interested in` |
| experience | `Years in RUB` (band: 0-5, 6-15, 16+) |
| excitement | `Excitement to attend` |
| timestamp | `Registered at` |

Only these columns are read. Emergency contacts, accessibility, dietary, room, check-in and other private columns are dropped on load.
Rows whose `Status` says cancelled / withdrawn / declined are left out; repeat registrations keep the latest per email.

## Privacy and access
- **Access code (recommended before sharing the link):** add one line to `.streamlit/secrets.toml`:
  `access_code = "choose-a-code"`. Everyone must type it before anything is shown. No line = open app.
  `make_secrets.py` keeps this line if you run it again.
- WhatsApp links appear only for people who agreed to share their mobile number.

## Networking passport setup
Two ways to scan, both end in the same stamp:
1. **The phone's own camera app.** The QR holds a link, so it opens the dashboard with the code filled in; the person picks
   their name and presses *Stamp my passport*. Needs the dashboard's web address: it is worked out automatically on a hosted
   address (e.g. `https://yourapp.streamlit.app`), or set `app_url = "https://..."` in `.streamlit/secrets.toml`
   (for a laptop on the venue wifi use its network address, e.g. `http://192.168.1.20:8501`, and start Streamlit with
   `--server.address 0.0.0.0`). On plain `localhost` the QR holds only the code.
2. **The Scan switch inside the dashboard.** Pick your name, switch on *Scan a QR code with the camera*, and point it at your
   colleague's QR: it stamps straight away. Browsers only allow the camera on `https://` addresses and on `localhost`, so
   for a phone this needs a hosted https address. Requires `opencv-python-headless` (in requirements.txt); without it the
   switch is hidden and typing the code still works.

Also add `passport_secret = "long random text"` (see `secrets.toml.example`) so codes can't be worked out.

It is **trust-based**: there is no login, so anyone can open any listed person's passport, and a determined person could
stamp without really meeting. Fine for fun and recognition; organisers should check the stamp list (Sheet or `passport.db`)
before giving prizes. Wrong codes are limited to 10 per browser session per hour.

## Emailing the saved contacts (optional)
Participants can email their shortlist (Excel + PDF) to themselves. It appears under **My shortlist → Email this list to me**
once an `[email]` section exists in `.streamlit/secrets.toml` (copy `.streamlit/secrets.toml.example` and edit it).
- The list is sent only to an address on the registration list, prefilled when the person picked their name on *Match me*.
- Limits: 3 emails per address per hour, 10 per browser session per hour.
- Use a dedicated sender mailbox and an **app password** (Gmail: Google Account → Security → 2-Step Verification → App passwords).
- Check your settings before the event:  `python3 test_email.py your.address@rub.edu.bt`
- A person appears in matching, topic search and the directory only if **Directory opt-in = Yes AND Consent to data use = Yes**.
- A mobile number is shown only if they also said **Yes to Consent to share mobile**.
- Keep `.streamlit/secrets.toml` private.

## Files
`app.py` pages and filters · `data.py` loading · `cleaning.py` tidying · `matching.py` scores · `ui.py` + `style.css` look · `network.py` interest network · `export.py` Excel/PDF downloads · `mailer.py` + `test_email.py` emailing · `passport.py` stamps and badges · `ratelimit.py` · `make_secrets.py`

## Putting it online (GitHub + Streamlit Community Cloud)
1. Push this folder to a **private** GitHub repository (`.gitignore` keeps secrets, stamps and real CSVs out).
2. On share.streamlit.io: New app, pick the repository, main file `app.py`. In *Advanced settings* choose Python 3.11 or newer
   and paste your secrets (the contents of `secrets.toml`) into the **Secrets** box.
3. Use a Google Sheet for the registrations and for passport stamps (`[passport] sheet_id`), because the app's local files are
   wiped when it restarts.
4. Set `app_url` to the address Streamlit gives you, so passport QR codes open it.
5. On a phone: open the link, then Share / menu, *Add to Home Screen*.

## On phones
The layout adapts to phone screens (iPhone and Android): a menu row at the top of each page, larger tap targets, 16px inputs
(no zoom when tapping a field), wrapped chart labels, a one-activity bar list instead of the wide heatmap, and tappable topic
groups instead of the interest-network picture. Phones are recognised from the browser's user-agent, so tablets and desktops
keep the full charts. The passport camera scan needs an https address.
