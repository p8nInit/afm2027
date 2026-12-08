"""
Awards list for the organisers: who made the most connections and earned the most badges.

For the system admin only. It is NOT part of the dashboard: you run it on your own computer, so participants
can never open it. It reads the same settings as the dashboard (.streamlit/secrets.toml and the stamp store).

    python3 export_leaderboard.py                    # writes afm2027_awards.xlsx and afm2027_awards.pdf
    python3 export_leaderboard.py --top 20           # how many names in the "Top" sheet (default 10)
    python3 export_leaderboard.py --out results      # results.xlsx and results.pdf

It ranks EVERYONE who agreed to share their profile (not only people who joined the public leaderboard).
The passport is trust-based, so check the "Check before awarding" column before handing out prizes.
"""
import argparse
from datetime import datetime
from pathlib import Path

import pandas as pd

import export
import passport
import social

HERE = Path(__file__).parent
RAPID_SECONDS = 60          # two stamps this close together look suspicious


def settings():
    import tomllib
    path = HERE / ".streamlit" / "secrets.toml"
    return tomllib.loads(path.read_text()) if path.exists() else {}


def open_stamps(secrets):
    cfg = dict(secrets.get("passport") or {})
    if cfg.get("sheet_id"):
        return passport.SheetStore(passport.open_sheet(secrets["gcp_service_account"], cfg["sheet_id"],
                                                       cfg.get("worksheet") or "passport"))
    return passport.SQLiteStore(cfg.get("db") or HERE / "passport.db")


def rapid_count(times):
    """How many stamps came less than RAPID_SECONDS after the previous one."""
    stamps = sorted(datetime.strptime(t, "%Y-%m-%d %H:%M:%S") for t in times)
    return sum(1 for a, b in zip(stamps, stamps[1:]) if (b - a).total_seconds() < RAPID_SECONDS)


def ranking(pool, pairs):
    """One row per person, best first: stamps, then badges, then colleges."""
    by = pool.set_index("pid", drop=False)
    n_colleges = by["institution"].nunique()
    rows = []
    for pid, me in by.iterrows():
        mine = [(a, b, ts) for a, b, ts in pairs if pid in (a, b)]
        met = passport.met_people(mine, pid, by)
        badges = passport.badges(me, met, n_colleges)
        earned = [b["title"] for b in badges if b["earned"]]
        rapid = rapid_count([ts for _, _, ts in mine])
        rows.append({
            "Name": me["name"], "College": me["institution"], "Designation": me["designation"],
            "Department": me["department"], "Email": me["email"],
            "Stamps": len(met), "Colleges met": met["institution"].nunique(),
            "Badges": len(earned), "Level": passport.level(len(met)),
            "Badge names": ", ".join(earned),
            "Check before awarding": f"{rapid} stamp(s) less than a minute apart" if rapid >= 3 else ""})
    table = pd.DataFrame(rows)
    table = table[table["Stamps"] > 0].sort_values(["Stamps", "Badges", "Colleges met", "Name"],
                                                    ascending=[False, False, False, True]).reset_index(drop=True)
    table.insert(0, "Rank", range(1, len(table) + 1))
    return table


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--top", type=int, default=10, help="names in the Top sheet (default 10)")
    parser.add_argument("--out", default="afm2027_awards", help="file name without extension")
    args = parser.parse_args()

    import data
    source = "Google Sheet (live)" if data.sheet_configured() else "Local file"
    df, _ = data.load(source)
    pool = df[df["consent"]].reset_index(drop=True)
    pairs = open_stamps(settings()).pairs()

    everyone = ranking(pool, pairs)
    if everyone.empty:
        raise SystemExit("No stamps have been recorded yet, so there is nothing to rank.")

    cols = ["Rank", "Name", "College", "Designation", "Stamps", "Colleges met", "Badges", "Level"]
    top = everyone.head(args.top)[cols + ["Check before awarding"]]
    badges = everyone.sort_values(["Badges", "Stamps", "Name"], ascending=[False, False, True]).head(args.top)
    badges = badges[["Name", "College", "Designation", "Badges", "Stamps", "Badge names"]]
    badges.insert(0, "Rank", range(1, len(badges) + 1))
    colleges = (everyone.groupby("College", sort=False).head(3)
                .sort_values(["College", "Rank"])[["College", "Rank", "Name", "Designation", "Stamps", "Badges"]])
    across = (everyone.sort_values(["Colleges met", "Stamps"], ascending=False).head(args.top)
              [["Name", "College", "Colleges met", "Stamps"]])

    xlsx = Path(f"{args.out}.xlsx")
    xlsx.write_bytes(export.to_xlsx_sheets({
        f"Top {args.top} by connections": top,
        f"Top {args.top} by badges": badges,
        "Most colleges met": across,
        "Top 3 per college": colleges,
        "Everyone ranked": everyone}))
    pdf = Path(f"{args.out}.pdf")
    pdf.write_bytes(export.to_pdf(
        top, f"Annual Faculty Meet 2027: top {args.top} connectors", widths=(0.6, 2, 2.4, 1.8, 0.8, 1, 0.8, 1.1, 2.2),
        subtitle=f"{len(everyone)} people collected at least one stamp. Ranked by stamps, then badges, then colleges met."))

    print(f"{len(everyone)} people have stamps.\n")
    print(top[cols].head(min(args.top, 10)).to_string(index=False))
    flagged = int((everyone["Check before awarding"] != "").sum())
    print(f"\nWrote {xlsx} and {pdf}." + (f"\n{flagged} person(s) are flagged in the 'Check before awarding' column." if flagged else ""))


if __name__ == "__main__":
    main()
