# SPDX-FileCopyrightText: Copyright © 2026, Jared W. Cook
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Verify private SMTP and authenticated TLS IMAP on a disposable host."""

import imaplib
import os
import smtplib
import ssl
import sys
import time
import uuid
from email.message import EmailMessage


def main() -> None:
    """Reject unwanted recipients, deliver a fixture, and read it over IMAPS."""
    cert, mailbox, alias = sys.argv[1:]
    password = os.environ["MAIL_FIXTURE_PASSWORD"]
    identifier = f"<{uuid.uuid4()}@example.invalid>"
    message = EmailMessage()
    message["From"] = mailbox
    message["To"] = alias
    message["Subject"] = "Disposable mail verification"
    message["Message-ID"] = identifier
    message.set_content("Local delivery verification.")
    with smtplib.SMTP("127.0.0.1", 25, timeout=10) as smtp:
        for recipient in ("unknown@example.invalid", "external@example.net"):
            smtp.ehlo()
            smtp.mail(mailbox)
            code, _ = smtp.rcpt(recipient)
            assert 500 <= code < 600, f"Unwanted recipient accepted: {recipient}"
            smtp.rset()
        assert smtp.send_message(message) == {}
    context = ssl.create_default_context(cafile=cert)
    with imaplib.IMAP4_SSL("localhost", 993, ssl_context=context, timeout=10) as imap:
        try:
            imap.login("unknown@example.invalid", password)
        except imaplib.IMAP4.error:
            pass
        else:
            raise AssertionError("Unknown mailbox authenticated")
        imap.login(mailbox, password)
        imap.select("INBOX", readonly=True)
        for _ in range(20):
            result, records = imap.search(None, "HEADER", "Message-ID", identifier)
            if result == "OK" and records[0]:
                result, content = imap.fetch(records[0].split()[-1], "(BODY.PEEK[])")
                assert result == "OK" and any(
                    isinstance(record, tuple)
                    and b"Local delivery verification." in record[1]
                    for record in content
                )
                return
            time.sleep(1)
    raise AssertionError("SMTP delivery was not visible over encrypted IMAP")


if __name__ == "__main__":
    main()
