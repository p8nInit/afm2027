"""
Send everyone their follow-up list (the people they met, saved or agreed to meet, with their notes).
Run it once, a few days after the meet. It is not part of the dashboard; you run it on your own computer.

    python3 send_followups.py --dry-run               # shows who would get an email, sends nothing
    python3 send_followups.py --only me@rub.edu.bt    # sends just one, to check how it looks
    python3 send_followups.py                         # sends to everyone who has at least one contact

It reads the same settings as the dashboard (.streamlit/secrets.toml: [email], [passport], the Google Sheet).
Only people who agreed to share their profile are included, and only they receive an email.
"""
import argparse
import time
import tomllib
from pathlib import Path

import export
import mailer
import passport
import social

HERE = Path(__file__).parent
WIDTHS = (1.5, 1.7, 1.5, 2.3, 1.2, 1.4, 2.3)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dry-run", action="store_true", help="list who would get an email, send nothing")
    parser.add_argument("--only", metavar="EMAIL", help="send only to this registered address")
    args = parser.parse_args()

    secrets_path = HERE / ".streamlit" / "secrets.toml"
    secrets = tomllib.loads(secrets_path.read_text()) if secrets_path.exists() else {}
    settings = mailer.settings_from(secrets.get("email"))
    if settings is None and not args.dry_run:
        raise SystemExit("secrets.toml has no usable [email] section (it needs at least host and username).")

    import data                                        # imported late: it needs the same settings folder
    source = "Google Sheet (live)" if data.sheet_configured() else "Local file"
    df, info = data.load(source)
    pool = df[df["consent"]].reset_index(drop=True)
    by = pool.set_index("pid", drop=False)

    cfg = dict(secrets.get("passport") or {})
    if cfg.get("sheet_id"):
        creds = secrets["gcp_service_account"]
        stamps = passport.SheetStore(passport.open_sheet(creds, cfg["sheet_id"], cfg.get("worksheet") or "passport"))
        events = social.SheetEvents(social.open_events_sheet(creds, cfg["sheet_id"], cfg.get("events_worksheet") or "events"))
    else:
        stamps = passport.SQLiteStore(cfg.get("db") or HERE / "passport.db")
        events = social.SQLiteEvents(cfg.get("events_db") or HERE / "social.db")
    pairs, rows = stamps.pairs(), events.rows()

    sent = skipped = failed = 0
    for _, person in pool.iterrows():
        if not person["email"] or (args.only and person["email"].lower() != args.only.strip().lower()):
            continue
        ids, _ = social.contacts_for(person["pid"], pairs, rows, set(by.index))
        if not ids:
            skipped += 1
            continue
        notes = social.notes_of(rows, person["pid"])
        table = social.contact_table(by.loc[ids], notes)
        print(f"{person['name']} <{person['email']}>: {len(ids)} contact(s)", end="")
        if args.dry_run:
            print("  [dry run]")
            sent += 1
            continue
        xlsx = export.to_xlsx(table, "My contacts")
        pdf = export.to_pdf(table, "My contacts", WIDTHS, subtitle=f"{len(table)} people from the Annual Faculty Meet 2027")
        msg = mailer.build_followup(settings, person["name"], person["email"],
                                    list(zip(table["Name"], table["College"], table["Follow up"], table["My note"], strict=True)),
                                    [("my_afm2027_contacts.xlsx", XLSX, xlsx), ("my_afm2027_contacts.pdf", "application/pdf", pdf)])
        try:
            mailer.send(settings, msg)
            print("  sent")
            sent += 1
        except mailer.MailError as e:
            print(f"  FAILED: {e}")
            failed += 1
        time.sleep(0.5)                                   # be gentle with the mail server
    print(f"\nDone: {sent} {'would be sent' if args.dry_run else 'sent'}, {skipped} with no contacts, {failed} failed.")


if __name__ == "__main__":
    main()
