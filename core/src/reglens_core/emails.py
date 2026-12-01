"""Account and organisation emails, in the RegLens look (paper, ink, violet stamp).

Each builder returns a mailer Message (HTML + plain text). Everything a person typed (names,
organisation names, messages) is escaped. Layout is table-based with inline styles so it
holds up in Gmail, Outlook and phone mail apps: no images, gradients or web fonts.

Every email is drawn as a "RegLens Post" slip, the same note the contact form folds into a
paper plane: a violet top edge, a slip header with what the email is about and a reference
on the right, then the content.
"""

from datetime import UTC, datetime
from html import escape
from urllib.parse import quote

from reglens_core.mailer import Message

INK, SOFT, FAINT = "#1e2a3a", "#4a5668", "#7b8794"
PAPER, SHEET, RULE = "#eef2ec", "#fbfcf9", "#d6ddd3"
STAMP, TEAL, RED = "#5a3e9e", "#2e6f6a", "#b3262e"
SANS = "-apple-system,'Segoe UI',Roboto,Arial,sans-serif"
SERIF = "Georgia,'Times New Roman',serif"
DISCLAIMER = (
    "RegLens is a research assistant, not legal advice. Not affiliated with or endorsed by "
    "the Reserve Bank of India."
)


def _button(href: str, label: str) -> str:
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" style="margin:24px 0 4px">'
        f'<tr><td style="background:{STAMP};border-radius:10px">'
        f'<a href="{escape(href)}" style="display:inline-block;padding:13px 24px;'
        f'font:700 15px {SANS};color:#ffffff;text-decoration:none">{escape(label)}</a>'
        "</td></tr></table>"
    )


def _logo() -> str:
    # A lens: an ink ring with a violet pupil, built from table cells so no client drops it.
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0"><tr>'
        f'<td width="16" height="16" align="center" valign="middle" style="width:16px;height:16px;'
        f'border:3px solid {INK};border-radius:50%;line-height:0;font-size:0">'
        f'<span style="display:inline-block;width:7px;height:7px;border-radius:50%;'
        f'background:{STAMP}"></span></td>'
        f'<td style="padding-left:9px;font:800 19px {SANS};color:{INK};letter-spacing:-0.3px">'
        "RegLens</td></tr></table>"
    )


def _layout(heading: str, body_html: str, why: str, preheader: str, kicker: str, ref: str) -> str:
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta name="color-scheme" content="light"><title>{escape(heading)}</title></head>
<body style="margin:0;padding:0;background:{PAPER}">
<span style="display:none;max-height:0;overflow:hidden;opacity:0">{escape(preheader)}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{PAPER}">
<tr><td align="center" style="padding:32px 14px 40px">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px">
    <tr><td style="padding:0 2px 18px">{_logo()}</td></tr>
    <tr><td style="background:{SHEET};border:1px solid {RULE};border-top:5px solid {STAMP};
        border-radius:14px">
      <table role="presentation" width="100%" cellpadding="0" cellspacing="0">
        <tr><td style="padding:14px 28px 12px;border-bottom:1px dashed {RULE};font:700 12px {SANS};
            color:{STAMP}">RegLens Post <span style="color:{FAINT};font-weight:400">
            &nbsp;/&nbsp; {escape(kicker)}</span></td>
          <td align="right" style="padding:14px 28px 12px;border-bottom:1px dashed {RULE};
            font:12px {SANS};color:{FAINT};white-space:nowrap">{escape(ref)}</td></tr>
        <tr><td colspan="2" style="padding:26px 28px 28px">
          <h1 style="margin:0 0 16px;font:800 23px/1.25 {SANS};color:{INK};letter-spacing:-0.4px">{heading}</h1>
          {body_html}
        </td></tr>
      </table>
    </td></tr>
    <tr><td style="padding:20px 6px 0;font:12px/1.6 {SANS};color:{FAINT}">
      {escape(why)}<br>{escape(DISCLAIMER)}
    </td></tr>
  </table>
</td></tr></table></body></html>"""


def _p(text: str, *, soft: bool = False) -> str:
    color = SOFT if soft else INK
    return f'<p style="margin:0 0 12px;font:16px/1.6 {SERIF};color:{color}">{text}</p>'


def _message(to: str, subject: str, heading: str, paragraphs: list[str], button: tuple[str, str] | None,
             why: str, text_lines: list[str], *, kicker: str, ref: str | None = None,
             preheader: str | None = None) -> Message:  # fmt: skip
    """`heading` is HTML: escape anything a person typed before passing it."""
    body = "".join(paragraphs) + (_button(*button) if button else "")
    text = "\n\n".join(
        text_lines + ([f"{button[1]}: {button[0]}"] if button else []) + [why, DISCLAIMER]
    )
    ref = ref or datetime.now(UTC).strftime("%d %b %Y")
    html = _layout(heading, body, why, (preheader or text_lines[0])[:140], kicker, ref)
    return Message(to, subject, text, html)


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
        kicker="Welcome",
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
        kicker="Security notice",
        ref=stamp,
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
        kicker="Organisation",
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
        kicker="Organisation",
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
        kicker="New member",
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
        kicker="Invitation",
    )


# --- contact form --------------------------------------------------------------------------


def _row(label: str, value_html: str) -> str:
    return (
        f'<tr><td valign="top" style="padding:9px 16px 7px 0;width:72px;font:12px/1.5 {SANS};'
        f'color:{FAINT}">{label}</td>'
        f'<td style="padding:7px 0;font:600 15px/1.5 {SANS};color:{INK};word-break:break-word">'
        f"{value_html}</td></tr>"
    )


def contact(to: str, name: str | None, sender: str, message: str, site: str, *,
            number: int | None = None, when: datetime | None = None) -> Message:  # fmt: skip
    when = when or datetime.now(UTC)
    sent = when.strftime("%d %b %Y, %H:%M UTC")
    who = name or sender
    first = (name.split()[0] if name else sender.split("@")[0])[:40]
    body = escape(message).replace("\n", "<br>")
    reply = f"mailto:{sender}?subject={quote('Re: your message to RegLens')}"
    sender_link = (
        f'<a href="mailto:{escape(sender)}" style="color:{TEAL};text-decoration:underline">'
        f"{escape(sender)}</a>"
    )
    details = (
        '<table role="presentation" cellpadding="0" cellspacing="0" width="100%" '
        f'style="margin:0 0 18px;border-top:1px solid {RULE};border-bottom:1px solid {RULE}">'
        + (_row("Name", escape(name)) if name else "")
        + _row("Email", sender_link)
        + _row("Sent", f'<span style="font-weight:400">{escape(sent)}</span>')
        + "</table>"
    )
    letter = (
        '<table role="presentation" cellpadding="0" cellspacing="0" width="100%"><tr>'
        f'<td style="background:#ffffff;border:1px solid {RULE};border-left:4px solid {TEAL};'
        f"border-radius:4px 10px 10px 4px;padding:18px 20px;font:16px/1.65 {SERIF};color:{INK};"
        f'word-break:break-word">{body}</td></tr></table>'
    )
    msg = _message(
        to,
        f"RegLens: message from {who}",
        f"{escape(first)} wrote to RegLens",
        [details, letter],
        (reply, f"Reply to {first}"),
        f"Sent from the contact form on {site}. Replying to this email answers {sender}.",
        [f"From {who} <{sender}>, {sent}:", message],
        kicker="Contact form",
        ref=f"No. {number:04d}" if number is not None else when.strftime("%d %b %Y"),
        preheader=message,
    )
    msg.reply_to = sender
    return msg


# --- weekly digest without an account -------------------------------------------------------

_TYPE_NAMES = {
    "bank": "banks",
    "digital_lender": "NBFCs and digital lenders",
    "payment_aggregator": "payment aggregators",
    "ppi_issuer": "wallet (PPI) issuers",
}


def digest_confirm(to: str, business_types: list[str], link: str, site: str) -> Message:
    scope = (
        ", ".join(_TYPE_NAMES.get(t, t) for t in business_types)
        if business_types
        else "every kind of regulated entity RegLens covers"
    )
    return _message(
        to,
        "Confirm your RegLens weekly digest",
        "One click to start the digest",
        [
            _p(
                "Every Monday, RegLens emails what changed in the RBI rules it tracks the week "
                f"before: new directions, amended paragraphs and new obligations, for {escape(scope)}. "
                "Only changes a person has checked are included, and a quiet week sends nothing."
            ),  # fmt: skip
            _p(
                "Press the button to confirm. Nothing is sent until you do.",
                soft=True,
            ),
        ],
        (link, "Confirm the weekly digest"),
        "You're getting this because someone entered your address on RegLens. Didn't ask for "
        "it? Ignore this email and you won't hear from us again.",
        [
            f"Confirm the RegLens weekly digest of RBI rule changes for {scope}.",
            "Nothing is sent until you confirm.",
        ],
        kicker="Weekly digest",
    )


# --- followed paragraphs --------------------------------------------------------------------


def change_alert(to: str, changes: list, site: str) -> Message:  # list[watch.Change]
    """One email per person, listing every approved change to what they follow."""
    blocks, lines = [], []
    for c in changes:
        title = c.document_title.split(" (Updated")[0]
        when = c.effective_from.strftime("%d %b %Y") if c.effective_from else "date not stated"
        link = f"{site}/documents/{c.document_id}" + (
            f"?para={c.paragraph_id}" if c.paragraph_id else ""
        )
        old = (
            f'<div style="margin:8px 0 0;padding:10px 12px;background:#fbeeee;border-left:3px solid {RED};'
            f'font:14px/1.55 {SERIF};color:{SOFT};text-decoration:line-through">{escape(c.old_text[:900])}</div>'
            if c.old_text
            else ""
        )
        new = (
            f'<div style="margin:6px 0 0;padding:10px 12px;background:#eef6f1;border-left:3px solid {TEAL};'
            f'font:15px/1.6 {SERIF};color:{INK}">{escape(c.new_text[:1200])}</div>'
            if c.new_text
            else f'<p style="margin:6px 0 0;font:14px {SANS};color:{RED}">This paragraph was deleted.</p>'
        )
        blocks.append(
            f'<div style="margin:0 0 22px;padding:0 0 18px;border-bottom:1px dashed {RULE}">'
            f'<p style="margin:0;font:700 15px/1.4 {SANS};color:{INK}">{escape(title)}, '
            f'<span style="color:{STAMP}">&para;&thinsp;{escape(c.para_no)}</span></p>'
            f'<p style="margin:2px 0 0;font:12px {SANS};color:{FAINT}">{escape(c.action.capitalize())}, '
            f"in force from {escape(when)}</p>{old}{new}"
            f'<p style="margin:10px 0 0;font:13px {SANS}"><a href="{escape(link)}" '
            f'style="color:{TEAL}">Read it in the document</a></p></div>'
        )
        lines.append(
            f"{title}, paragraph {c.para_no} ({c.action}, in force from {when})\n"
            + (f"Was: {c.old_text[:600]}\n" if c.old_text else "")
            + (f"Now: {c.new_text[:900]}\n" if c.new_text else "Now: deleted\n")
            + link
        )
    n = len(changes)
    heading = "A paragraph you follow changed" if n == 1 else f"{n} paragraphs you follow changed"
    msg = _message(
        to,
        f"RegLens: {heading.lower()}",
        heading,
        [
            _p(
                "A reviewer has checked this change against RBI's text and approved it. "
                "RegLens now uses the new wording for questions from its date on.",
                soft=True,
            ),
            *blocks,
        ],
        (f"{site}/following", "See everything you follow"),
        "You're getting this because you follow these paragraphs on RegLens. Unfollow them on "
        "the Following page.",
        [heading + ".", *lines],
        kicker="Change alert",
    )
    return msg
