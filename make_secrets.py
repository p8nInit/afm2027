"""
Turn a downloaded Google service-account JSON key into .streamlit/secrets.toml.

Usage (in the folder with app.py):
    python3 make_secrets.py  path/to/key.json  SHEET_ID_OR_URL  [worksheet name]
"""
import json
import pathlib
import re
import sys

if len(sys.argv) < 3:
    sys.exit(__doc__)

key = json.loads(pathlib.Path(sys.argv[1]).expanduser().read_text())
if key.get("type") != "service_account":
    sys.exit("That file isn't a service-account key (type should be 'service_account').")

sheet = sys.argv[2]
m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", sheet)   # accept a full URL too
sheet_id = m.group(1) if m else sheet

q = json.dumps   # JSON string escaping is valid TOML basic-string escaping
lines = [f"sheet_id = {q(sheet_id)}"]
if len(sys.argv) > 3:
    lines.append(f"worksheet = {q(sys.argv[3])}")
lines += ["", "[gcp_service_account]"] + [f"{k} = {q(v)}" for k, v in key.items()]

out = pathlib.Path(".streamlit/secrets.toml")
out.parent.mkdir(exist_ok=True)
if out.exists():                                   # keep the settings you added by hand
    previous = out.read_text()
    for name in ("access_code", "passport_secret", "app_url"):
        kept = re.search(rf"^{name}\s*=.*$", previous, re.M)
        if kept:
            lines.insert(0, kept.group(0))
    for table in ("email", "passport"):
        block = re.search(rf"^\[{table}\][^\n]*\n(?:(?!\[)[^\n]*\n?)*", previous, re.M)
        if block:
            lines += ["", block.group(0).rstrip()]

out.write_text("\n".join(lines) + "\n")

gi = pathlib.Path(".gitignore")
existing = gi.read_text() if gi.exists() else ""
if ".streamlit/secrets.toml" not in existing:
    gi.write_text(existing + ("\n" if existing and not existing.endswith("\n") else "") + ".streamlit/secrets.toml\n*.json\n")

print(f"Wrote {out}  (sheet_id = {sheet_id})")
print(f"Now share the Google Sheet with:  {key['client_email']}  (Viewer)")
