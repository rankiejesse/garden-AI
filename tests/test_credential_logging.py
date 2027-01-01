import logging
from io import StringIO
import sys

from starlette.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route
from uvicorn.logging import AccessFormatter

from flower_garden.credential_logging import install, redact, run_redacted
from flower_garden.multiplayer import WorldError, response


LINK = "link_" + "a" * 43
SESSION = "b" * 43


def test_redacts_raw_url_encoded_and_named_credentials():
    message = f"token={LINK}&page=2 token%3D{LINK.replace('_', '%5F')} garden_session={SESSION}"
    result = redact(message)
    assert LINK not in result and SESSION not in result and "%5F" not in result
    assert "&page=2" in result
    assert "secret-value" not in redact("Authorization: Bearer secret-value")
    assert "f" * 64 not in redact('data-proof="' + "f" * 64 + '"')
    assert "e" * 64 not in redact("X-Garden-Proof: " + "e" * 64)


def test_redacts_httpx_url_and_exception_before_handlers(caplog):
    previous = logging.getLogRecordFactory()
    try:
        install()
        factory = logging.getLogRecordFactory()
        install()
        assert logging.getLogRecordFactory() is factory
        with TestClient(Starlette(routes=[Route("/mcp", _response)])) as client:
            with caplog.at_level(logging.INFO):
                assert client.get("/mcp", params={"token": LINK}).status_code == 200
                try:
                    raise RuntimeError(f"request failed: ?token={LINK}")
                except RuntimeError:
                    logging.getLogger("garden.test").exception("Browser session %s", SESSION)
        assert "HTTP Request" in caplog.text
        assert "RuntimeError" in caplog.text
        assert LINK not in caplog.text and SESSION not in caplog.text
    finally:
        logging.setLogRecordFactory(previous)


async def _response(request):
    return Response()


def test_cli_scrubs_stdout_stderr_and_preserves_exit_code(capsys):
    code = (
        "import sys; token='link_'+'a'*43; print(f'token={token}'); "
        "print(f'failed due to {token}', file=sys.stderr); sys.exit(7)"
    )
    assert run_redacted([sys.executable, "-c", code]) == 7
    out = capsys.readouterr().out
    assert "failed due to" in out and LINK not in out
    assert out.count("[redacted]") == 2


def test_tool_error_payload_cannot_echo_credentials():
    def fail():
        raise WorldError(f"Could not open ?token={LINK}")

    assert response(fail) == {"ok": False, "error": "Could not open ?token=[redacted]"}


def test_uvicorn_access_preserves_format_and_hides_query_string(capsys):
    previous = logging.getLogRecordFactory()
    logger = logging.getLogger("uvicorn.access")
    old_settings = logger.level, logger.propagate, logger.disabled
    stream = StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(AccessFormatter('%(client_addr)s "%(request_line)s" %(status_code)s', use_colors=False))
    try:
        install()
        logger.setLevel(logging.INFO)
        logger.propagate = logger.disabled = False
        logger.addHandler(handler)
        logger.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:9000", "POST",
                    "/mcp?token=" + LINK + "&opaque=private-value", "1.1", 200)
        assert '"POST /mcp HTTP/1.1" 200' in stream.getvalue()
        assert LINK not in stream.getvalue()
        assert "private-value" not in stream.getvalue()
        assert not capsys.readouterr().err
    finally:
        logger.removeHandler(handler)
        logger.setLevel(old_settings[0])
        logger.propagate, logger.disabled = old_settings[1:]
        logging.setLogRecordFactory(previous)
