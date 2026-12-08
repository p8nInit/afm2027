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
- **Find collaborators** – *Match me* (reasons, **Mutual** badge, ready-written **Email / WhatsApp** intros, **Request meet-up**),
  *Find an expert*, *My shortlist* (Excel, PDF or **Save to phone**), *Directory*
- **Explore interests** – *Browse by interest*, *Search a topic*, *Interest map*
- **Meet-ups** – *Meet-up requests* (ask a colleague for a time and place; they accept or decline; contact details show once accepted)
  and *Topic tables* (small groups around a topic, with seats; tables that suit your interests come first)
- **Collaboration board** – post "looking for a co-author", "need a method", "offering expertise" or a call for collaborators;
  colleagues reply with one tap and the author sees their name and contact details. *Mentors* lists senior colleagues who offer
  research mentorship, closest to your interests first.
- **Networking passport** – *My passport* (QR code, stamps, badges, level, PDF/JPEG sheet), *Bingo* (3 x 3 card),
  *Leaderboard* (colleges, plus individuals who opt in)
- **My space** – every person you met, saved or agreed to meet, with a private **note and follow-up tag**; **Save to phone**
  (.vcf), Excel, PDF and email; your **research profile** (current project, ORCID, Google Scholar), **people you may have missed**,
  **feedback**, and the **language** switch (English / Dzongkha menus)
- **Skills landscape**, **Registrations** – the overview charts

Pick your name once; every page remembers it for the visit. Sidebar filters apply to Overview, Skills and Registrations.

## Where the registration data comes from
Nothing to choose in the app. It reads the **Google Sheet** when `.streamlit/secrets.toml` has one
(`python3 make_secrets.py KEY.json "SHEET_URL" "tab name"`), otherwise a CSV next to `app.py`: **`registrations.csv`** if it exists,
else the simulated sample. For the real data, put the export next to `app.py` named `registrations.csv`. It is in `.gitignore`
so real names are not pushed to GitHub by accident; for Streamlit Cloud use the Google Sheet.

## Where meet-ups, notes, tables and posts are kept
Same place as passport stamps: a Google Sheet when `[passport] sheet_id` is set (a tab called `events`, made automatically; the
service account needs **Editor** access), otherwise `social.db` next to `app.py`. **On Streamlit Community Cloud use the Sheet:**
a local file is wiped whenever the app restarts. Organisers can read the Sheet, so tell participants that notes are private to
other participants but not to the organisers.

## After the meet
Run `python3 send_followups.py --dry-run` (then without `--dry-run`) on your own computer a few days later: everyone who met, saved or
agreed to meet someone gets an email with their contacts and notes (Excel + PDF). `--only me@rub.edu.bt` sends just one, to preview.
Feedback is in the `events` tab (rows where `kind` is `feedback`).

## Awards list (admin only)
`python3 export_leaderboard.py` (on your own computer, not in the app) writes `afm2027_awards.xlsx` and `.pdf`: top connectors, top badge
earners, most colleges met, top 3 per college and everyone ranked. It ranks everyone who agreed to share their profile, and flags
people with many stamps less than a minute apart in a "Check before awarding" column. Options: `--top 20`, `--out name`.

## Add to Home Screen
`static/` holds the icon and `manifest.json` (served because `.streamlit/config.toml` sets `enableStaticServing`). iPhone: Safari
Share, then Add to Home Screen. Android: Chrome menu, then Add to Home screen / Install app.

## Dzongkha menus
`translations.py` holds the menu names. The Dzongkha is a **draft: please have a Dzongkha speaker check it** before the meet.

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
Participants can email their contacts (Excel + PDF) to themselves. It appears under **My space → My contacts** and **My shortlist**
once an `[email]` section exists in `.streamlit/secrets.toml` (copy `.streamlit/secrets.toml.example` and edit it).
- The list is sent only to an address on the registration list, prefilled with the name they picked.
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
