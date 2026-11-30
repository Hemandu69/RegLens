"""Sending account emails without slowing or breaking the request that triggered them.

Routes queue `deliver(message)` as a FastAPI background task: the response goes out first,
then the email. A failed email is logged (without the address) and never raised, so a mail
outage can't stop anyone signing in or joining an organisation.
"""

import logging

from reglens_core.config import settings
from reglens_core.mailer import MailError, Message, make_mailer

log = logging.getLogger("reglens.notify")


def site() -> str:
    return settings.site_url.rstrip("/")


def deliver(message: Message) -> bool:
    try:
        make_mailer().send(message)
        return True
    except MailError as exc:
        log.warning("email not sent (%s): %s", message.subject[:60], exc)
    except Exception as exc:  # noqa: BLE001 - background task: never crash the worker
        log.warning("email not sent (%s): %s", message.subject[:60], exc.__class__.__name__)
    return False
