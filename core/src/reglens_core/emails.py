"""Account and organisation emails, in the RegLens look (paper, ink, violet stamp).

Each builder returns a mailer Message (HTML + plain text). Everything a person typed (names,
organisation names, messages) is escaped. Layout is table-based with inline styles so it
holds up in Gmail, Outlook and phone mail apps.
"""

from datetime import datetime
from html import escape

from reglens_core.mailer import Message

INK, SOFT, FAINT = "#1e2a3a", "#4a5668", "#7b8794"
PAPER, SHEET, RULE = "#eef2ec", "#f8faf6", "#d6ddd3"
STAMP, TEAL, RED = "#5a3e9e", "#2e6f6a", "#b3262e"
DISCLAIMER = (
    "RegLens is a research assistant, not legal advice. Not affiliated with or endorsed by "
    "the Reserve Bank of India."
)


def _button(href: str, label: str) -> str:
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:22px 0 6px">'
        f'<tr><td style="background:{STAMP};border-radius:10px">'
        f'<a href="{escape(href)}" style="display:inline-block;padding:12px 22px;'
        f'font:700 15px Arial,sans-serif;color:#ffffff;text-decoration:none">{escape(label)}</a>'
        "</td></tr></table>"
    )


def _layout(heading: str, body_html: str, why: str, preheader: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>{escape(heading)}</title></head>
<body style="margin:0;padding:0;background:{PAPER}">
<span style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER}">
<tr><td align="center" style="padding:28px 14px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:580px">
    <tr><td style="padding:0 4px 16px">
      <span style="display:inline-block;width:22px;height:22px;border-radius:50%;border:3px solid {INK};
        box-sizing:border-box;vertical-align:middle;background:radial-gradient({STAMP} 30%,transparent 32%)"></span>
      <span style="font:800 20px Arial,sans-serif;color:{INK};vertical-align:middle;margin-left:6px">RegLens</span>
    </td></tr>
    <tr><td style="background:{SHEET};border:1px solid {RULE};border-left:4px solid {STAMP};
        border-radius:14px;padding:28px 28px 24px">
      <h1 style="margin:0 0 14px;font:800 24px/1.25 Arial,sans-serif;color:{INK}">{escape(heading)}</h1>
      {body_html}
    </td></tr>
    <tr><td style="padding:18px 6px 0;font:12px/1.55 Arial,sans-serif;color:{FAINT}">
      {escape(why)}<br>{escape(DISCLAIMER)}
    </td></tr>
  </table>
</td></tr></table></body></html>"""


def _p(text: str, *, soft: bool = False) -> str:
    color = SOFT if soft else INK
    return f'<p style="margin:0 0 12px;font:16px/1.55 Georgia,serif;color:{color}">{text}</p>'


def _message(to: str, subject: str, heading: str, paragraphs: list[str], button: tuple[str, str] | None,
             why: str, text_lines: list[str]) -> Message:  # fmt: skip
    body = "".join(paragraphs) + (_button(*button) if button else "")
    text = "\n\n".join(
        text_lines + ([f"{button[1]}: {button[0]}"] if button else []) + [why, DISCLAIMER]
    )
    return Message(to, subject, text, _layout(heading, body, why, text_lines[0][:120]))


# --- accounts ------------------------------------------------------------------------------


def welcome(to: str, name: str | None, site: str) -> Message:
    who = escape(name.split()[0]) if name else "there"
    return _message(
        to,
        "Welcome to RegLens",
        f"Welcome, {who}",
        [
            _p(
                "RegLens reads the RBI directions on KYC, digital lending, payment aggregators and "
                "prepaid instruments, and answers questions with the exact paragraph behind every "
                "line. When the directions don't cover something, it says so instead of guessing."
            ),  # fmt: skip
            _p(
                "Start by creating your organisation, or join your team's with their invite code. "
                "Your tracker, notes and question history stay private to your organisation.",
                soft=True,
            ),  # fmt: skip
        ],
        (f"{site}/org", "Set up your organisation"),
        "You're getting this because you just created a RegLens account.",
        [
            f"Welcome to RegLens, {name or 'there'}.",
            "RegLens answers questions about RBI directions with the exact paragraph behind every "
            "line, and says when something isn't covered.",
            "Create your organisation or join your team's with their invite code.",
        ],
    )


def signin_notice(to: str, name: str | None, when: datetime, site: str) -> Message:
    stamp = when.strftime("%d %b %Y, %H:%M UTC")
    return _message(
        to,
        "New sign-in to RegLens",
        "New sign-in to your account",
        [
            _p(
                f"Someone signed in to RegLens as <strong>{escape(to)}</strong> on {escape(stamp)}."
            ),
            _p(
                "If this was you, there's nothing to do. If it wasn't, sign out of your Google or "
                "GitHub account everywhere and change its password: RegLens has no password of its own.",
                soft=True,
            ),  # fmt: skip
        ],
        (f"{site}/org", "Review your account"),
        "We send at most one of these a day. Turn them off on your Organisation page.",
        [
            f"New sign-in to RegLens as {to} on {stamp}.",
            "If it wasn't you, secure your Google or GitHub account.",
        ],  # fmt: skip
    )


# --- organisations -------------------------------------------------------------------------


def org_created(to: str, org: str, invite_code: str | None, site: str) -> Message:
    code = (
        _p(
            f'Your invite code: <span style="font:700 17px monospace;color:{STAMP}">'
            f"{escape(invite_code)}</span>. Colleagues sign in, then join with it."
        )  # fmt: skip
        if invite_code
        else ""
    )
    return _message(
        to,
        f"{org} is set up on RegLens",
        f"{escape(org)} is ready",
        [
            _p(
                "You're its admin. Tell RegLens what your business is, and the tracker and the "
                "weekly digest will show only the RBI rules that bind you."
            ),  # fmt: skip
            code,
        ],
        (f"{site}/org", "Invite your team"),
        f"You're getting this because you created {org} on RegLens.",
        [f"{org} is set up on RegLens and you're its admin."]
        + ([f"Invite code: {invite_code}"] if invite_code else []),
    )


def joined_member(to: str, org: str, site: str) -> Message:
    return _message(
        to,
        f"You've joined {org} on RegLens",
        f"You're in {escape(org)}",
        [
            _p(
                "You can now see your team's obligations tracker and question history, and you'll "
                "get the weekly digest of RBI changes for its business on Mondays."
            ),  # fmt: skip
        ],
        (f"{site}/tracker", "Open the tracker"),
        f"You're getting this because you joined {org} on RegLens.",
        [
            f"You've joined {org} on RegLens.",
            "Your team's tracker and history are now open to you.",
        ],
    )


def joined_admin(to: str, org: str, member: str, site: str) -> Message:
    return _message(
        to,
        f"{member} joined {org}",
        "A new member joined",
        [
            _p(
                f"<strong>{escape(member)}</strong> joined <strong>{escape(org)}</strong> with your "
                "invite code."
            ),  # fmt: skip
            _p(
                "If you didn't expect this, replace the invite code on the Organisation page: the "
                "old one stops working at once.",
                soft=True,
            ),  # fmt: skip
        ],
        (f"{site}/org", "See your members"),
        f"You're getting this because you're an admin of {org}.",
        [
            f"{member} joined {org} with your invite code.",
            "Didn't expect it? Replace the invite code on the Organisation page.",
        ],  # fmt: skip
    )


def invitation(to: str, org: str, inviter: str, invite_code: str, site: str) -> Message:
    return _message(
        to,
        f"{inviter} invited you to {org} on RegLens",
        f"Join {escape(org)} on RegLens",
        [
            _p(
                f"<strong>{escape(inviter)}</strong> invited you to their team on RegLens, a research "
                "assistant for RBI rules on KYC, lending, payment aggregators and prepaid "
                "instruments, with a shared tracker of what your team must do."
            ),  # fmt: skip
            _p(
                f'Sign in with Google or GitHub, then join with this code: <span style="font:700 17px '
                f'monospace;color:{STAMP}">{escape(invite_code)}</span>'
            ),  # fmt: skip
        ],
        (f"{site}/org?code={invite_code}", "Accept the invitation"),
        f"You're getting this because {inviter} entered your address on RegLens. Not expecting "
        "it? Ignore this email: nothing happens unless you sign in and join.",
        [
            f"{inviter} invited you to {org} on RegLens.",
            f"Sign in, then join with this code: {invite_code}",
        ],  # fmt: skip
    )


# --- contact form --------------------------------------------------------------------------


def contact(to: str, name: str | None, sender: str, message: str, site: str) -> Message:
    from_line = f"{name} <{sender}>" if name else sender
    body = escape(message).replace("\n", "<br>")
    msg = _message(
        to,
        f"RegLens: message from {name or sender}",
        "New message from the site",
        [
            _p(f"From <strong>{escape(from_line)}</strong>. Reply to this email to answer them."),
            f'<div style="margin:6px 0 4px;padding:14px 16px;background:#ffffff;border:1px solid {RULE};'
            f'border-radius:10px;font:15px/1.6 Georgia,serif;color:{INK}">{body}</div>',
        ],
        None,
        f"Sent from the contact form on {site}.",
        [f"From {from_line}:", message],
    )
    msg.reply_to = sender
    return msg
