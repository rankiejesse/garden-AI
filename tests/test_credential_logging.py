import logging
import sys

from starlette.testclient import TestClient
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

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
