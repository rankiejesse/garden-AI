"""Redact credentials before log records reach any handler."""

import logging
import os
import re
import subprocess
import sys
import traceback


_SECRET = re.compile(
    r"(?i)(?:link(?:_|%5f)[a-z0-9_-]{43}|(?<![a-z0-9_-])[a-z0-9_-]{43}(?![a-z0-9_-]))"
)
_FIELD = re.compile(
    r"""(?ix)
    ( (?: ["']? (?: token | player_key | garden_session | garden_saved_[0-9]+ |
                   authorization | password | account_proof | data-proof | x-garden-proof | csrf ) ["']? )
       (?:\s*[:=]\s*|%3[dD]) ["']? (?:Bearer\s+)? )
    ([^\s,"'&;<>{}\[\]]+)
    """
)


def redact(text: str) -> str:
    return _SECRET.sub("[redacted]", _FIELD.sub(r"\1[redacted]", text))


def install() -> None:
    previous = logging.getLogRecordFactory()
    if getattr(previous, "_garden_redacts_credentials", False):
        return

    def factory(*args, **kwargs):
        return _record_factory(previous(*args, **kwargs))

    factory._garden_redacts_credentials = True
    logging.setLogRecordFactory(factory)


def _record_factory(record):
    if record.name == "uvicorn.access":
        # AccessFormatter unpacks these five arguments after the factory runs.
        record.msg = '%s - "%s %s HTTP/%s" %d'
        if isinstance(record.args, tuple) and len(record.args) == 5:
            client, method, target, version, status = record.args
            record.args = (redact(str(client)), redact(str(method)),
                           redact(str(target).partition("?")[0]), redact(str(version)),
                           status if type(status) is int else 0)
        else:
            record.args = ("[unknown]", "[unknown]", "[redacted]", "?", 0)
    else:
        record.msg = redact(record.getMessage())
        record.args = ()
    if record.exc_info:
        record.exc_text = redact("".join(traceback.format_exception(*record.exc_info)).rstrip())
        record.exc_info = None
    elif record.exc_text:
        record.exc_text = redact(record.exc_text)
    if record.stack_info:
        record.stack_info = redact(record.stack_info)
    return record


def run_redacted(command: list[str]) -> int:
    """Stream command output through redaction, preserving the exit code."""
    with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          env={**os.environ, "PYTHONIOENCODING": "utf-8"},
                          text=True, encoding="utf-8", errors="replace") as child:
        for line in child.stdout:
            sys.stdout.write(redact(line))
            sys.stdout.flush()
        return child.wait()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if any(redact(arg) != arg for arg in sys.argv[1:]):
        raise SystemExit("Do not pass credentials as command-line arguments.")
    try:
        result = run_redacted(sys.argv[1:]) if len(sys.argv) > 1 else 2
    except OSError:
        print("Unable to run the command.", file=sys.stderr)
        result = 1
    raise SystemExit(result)
