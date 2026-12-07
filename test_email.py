"""
Check your email settings before the event. Sends one small test message.

Usage (in the folder with app.py):
    python3 test_email.py  your.address@rub.edu.bt
"""
import pathlib
import sys
import tomllib

import mailer

if len(sys.argv) != 2:
    sys.exit(__doc__)

path = pathlib.Path(".streamlit/secrets.toml")
if not path.exists():
    sys.exit("No .streamlit/secrets.toml found. Copy .streamlit/secrets.toml.example to secrets.toml and fill it in.")

settings = mailer.settings_from(tomllib.loads(path.read_text()).get("email"))
if settings is None:
    sys.exit("secrets.toml has no usable [email] section (it needs at least host and username).")

msg = mailer.build_message(settings, "colleague", sys.argv[1], [("Test Person", "Test College")], [])
msg.replace_header("Subject", "Test email from RUB Faculty Connect")
try:
    mailer.send(settings, msg)
except mailer.MailError as e:
    sys.exit(f"FAILED: {e}\n(server {settings['host']}:{settings['port']}, security {settings['security']}, "
             f"user {settings['username'] or '-'})")
print(f"Sent. Check the inbox (and spam folder) of {sys.argv[1]}.")
