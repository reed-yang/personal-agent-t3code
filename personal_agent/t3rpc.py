"""Local T3 orchestration RPC for confirmation cards. The thread CLI has no request command.

This uses T3's loopback WebSocket RPC (`/ws?orchestrationProtocol=2`, methods
`orchestration.getThreadProjection` and `orchestration.dispatchCommand`). It is an
internal interface of the T3 server, not a documented API, and may change between
T3 releases. Only confirmation cards depend on it, for Plan mode and cleanup; a failure
is reported as a `T3CliError` and the cards are retried on the next tick.

The session is a one-minute scoped credential issued with `t3 auth session issue`,
kept in memory only and revoked when the call ends. Only a loopback server is used.
"""
import json
import os
from contextlib import contextmanager
from itertools import count
from pathlib import Path

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect

from .t3cli import T3CliError, run_text


@contextmanager
def card_session(base_dir=None):
    base = Path(base_dir or os.environ.get("T3CODE_HOME") or Path.home() / ".t3")
    label = ["relay", "cards", "rpc"]
    try:
        state = json.loads((base / "userdata" / "server-runtime.json").read_text())
        os.kill(state["pid"], 0)
        port = int(state["port"])
        # The local CLI and socket must target the same T3 instance.
        if state["origin"] not in (f"http://127.0.0.1:{port}", f"http://localhost:{port}",
                                   f"http://[::1]:{port}"):
            raise ValueError("expected a loopback server")
        url = state["origin"].replace("http://", "ws://", 1) + "/ws?orchestrationProtocol=2"
        # Capture the credential in memory. Never include issuance output in diagnostics.
        issued = json.loads(run_text(
            ["auth", "session", "issue", "--scope", "orchestration:read", "--scope",
             "orchestration:operate", "--ttl", "1m", "--label", "pa relay cards", "--json"],
            base_dir=str(base)))
    except (OSError, ValueError, KeyError, TypeError, T3CliError):
        raise T3CliError(label, -1, "could not open a local T3 card session") from None
    try:
        with connect(url, additional_headers={"Authorization": "Bearer " + issued["token"]},
                     proxy=None, open_timeout=5, close_timeout=2, max_size=32 * 1024 * 1024) as ws:
            ids = count(1)

            def call(method, payload):
                request_id = str(next(ids))
                ws.send(json.dumps({"_tag": "Request", "id": request_id, "tag": method,
                                    "payload": payload, "headers": []}))
                frame = json.loads(ws.recv(timeout=10))
                if frame.get("_tag") != "Exit" or frame.get("requestId") != request_id:
                    raise T3CliError(label, -1, f"unexpected reply to {method}")
                result = frame["exit"]
                if result["_tag"] != "Success":
                    raise T3CliError(label, -1, f"T3 rejected {method}")
                return result["value"]

            yield call
    except (OSError, WebSocketException, ValueError, KeyError, TypeError) as exc:
        raise T3CliError(label, -1, f"card RPC failed ({type(exc).__name__})") from None
    finally:
        run_text(["auth", "session", "revoke", issued["sessionId"]], base_dir=str(base))
