"""
Emailing a saved-contacts list to a participant.

Settings live in .streamlit/secrets.toml under [email] (see secrets.toml.example).
No [email] section = the dashboard simply doesn't offer emailing.
"""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from ratelimit import RateLimiter  # noqa: F401  (re-exported for the app)

SUBJECT = "Your saved contacts from the Annual Faculty Meet 2027"


class MailError(Exception):
    """A sending problem, worded so it can be shown to a participant."""


def settings_from(raw):
    """Clean settings dict from the [email] secrets, or None when emailing isn't set up."""
    raw = dict(raw or {})
    host = str(raw.get("host") or "").strip()
    username = str(raw.get("username") or "").strip()
    from_address = str(raw.get("from_address") or username).strip()
    if not host or not from_address:
        return None
    port = int(raw.get("port") or 587)
    security = str(raw.get("security") or {465: "ssl"}.get(port, "starttls")).lower()
    return {
        "host": host, "port": port, "security": security,
        "username": username, "password": str(raw.get("password") or ""),
        "from_address": from_address,
        "from_name": str(raw.get("from_name") or "RUB Faculty Connect"),
        "reply_to": str(raw.get("reply_to") or "").strip(),
    }


def build_message(settings, to_name, to_address, people, attachments):
    """people = [(name, college), ...]; attachments = [(filename, mime type, bytes), ...]."""
    msg = EmailMessage()
    msg["Subject"] = SUBJECT
    msg["From"] = formataddr((settings["from_name"], settings["from_address"]))
    msg["To"] = formataddr((to_name, to_address))
    if settings["reply_to"]:
        msg["Reply-To"] = settings["reply_to"]

    listing = "\n".join(f"  - {name}, {college}" for name, college in people[:30])
    more = f"\n  ... and {len(people) - 30} more" if len(people) > 30 else ""
    msg.set_content(
        f"Dear {to_name},\n\n"
        f"Here are the {len(people)} colleague(s) you saved at the Annual Faculty Meet 2027. "
        f"Their contact details are in the attached Excel and PDF files.\n\n"
        f"{listing}{more}\n\n"
        f"You are receiving this because you asked for it on the RUB Faculty Connect dashboard. "
        f"If that wasn't you, you can ignore this message.\n\n"
        f"RUB Faculty Connect\n")
    for filename, mime, data in attachments:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg


def send(settings, msg):
    """Send one message. Raises MailError with a plain-language reason on failure."""
    try:
        context = ssl.create_default_context()
        if settings["security"] == "ssl":
            server = smtplib.SMTP_SSL(settings["host"], settings["port"], timeout=20, context=context)
        else:
            server = smtplib.SMTP(settings["host"], settings["port"], timeout=20)
        with server:
            if settings["security"] == "starttls":
                server.starttls(context=context)
            if settings["username"] and settings["password"]:
                server.login(settings["username"], settings["password"])
            server.send_message(msg)
    except smtplib.SMTPAuthenticationError as e:
        raise MailError("The mail server rejected the sender's login. Ask the organisers to check the "
                        "email settings.") from e
    except smtplib.SMTPRecipientsRefused as e:
        raise MailError("The mail server refused that address.") from e
    except smtplib.SMTPException as e:
        raise MailError("The mail server refused to send the message. Try again later, or use the "
                        "download buttons instead.") from e
    except (OSError, TimeoutError) as e:
        raise MailError("Couldn't reach the mail server. Try again later, or use the download buttons "
                        "instead.") from e


def build_followup(settings, to_name, to_address, people, attachments):
    """The after-the-meet email. people = [(name, college, follow-up tag, note), ...]."""
    msg = EmailMessage()
    msg["Subject"] = "Your follow-up list from the Annual Faculty Meet 2027"
    msg["From"] = formataddr((settings["from_name"], settings["from_address"]))
    msg["To"] = formataddr((to_name, to_address))
    if settings["reply_to"]:
        msg["Reply-To"] = settings["reply_to"]
    todo = [p for p in people if p[2] or p[3]]
    lines = "\n".join(f"  - {n}, {c}" + (f": {tag}" if tag else "") + (f" ({note})" if note else "")
                      for n, c, tag, note in todo[:20]) or "  (you did not add any follow-up notes)"
    msg.set_content(
        f"Dear {to_name},\n\n"
        f"Thank you for joining the Annual Faculty Meet 2027. You met, saved or agreed to meet {len(people)} "
        f"colleague(s). Their contact details, with your notes, are in the attached Excel and PDF files.\n\n"
        f"Your follow-up notes:\n{lines}\n\n"
        f"A short message in the first week is the best way to turn a good conversation into a collaboration.\n\n"
        f"RUB Faculty Connect\n")
    for filename, mime, data in attachments:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return msg
