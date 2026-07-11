"""Kshetra Collector — Unix socket receiver + SQLite WAL + /ingest flush loop.

Receives audit events from GovernedAgent SDK instances via Unix socket,
buffers them in a local SQLite database (WAL mode), and flushes them to the
Kshetra backend /ingest endpoint in background batches.

Deployment:
  - Run as a sidecar container alongside each agent container.
  - Mount a shared volume at /tmp for the socket and /buffer for the SQLite DB.
  - Set KSHETRA_DSN to the full DSN URL (including the API key).

Environment:
  KSHETRA_DSN            Full ingest DSN — https://{api_key}@kshetra.host/api/v1/ingest
  KSHETRA_SOCKET         Unix socket path (default: /tmp/kshetra.sock)
  KSHETRA_BUFFER_DB      SQLite buffer path (default: /buffer/events.db)
  KSHETRA_FLUSH_INTERVAL Seconds between flush attempts (default: 5)
  KSHETRA_BATCH_SIZE     Max events per flush (default: 50)
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import signal
import sqlite3
import sys
from pathlib import Path
from urllib.parse import urlparse

import httpx

log = logging.getLogger(__name__)

SOCKET_PATH = os.getenv("KSHETRA_SOCKET", "/tmp/kshetra.sock")
BUFFER_DB = os.getenv("KSHETRA_BUFFER_DB", "/buffer/events.db")
DSN = os.getenv("KSHETRA_DSN", "")
FLUSH_INTERVAL = float(os.getenv("KSHETRA_FLUSH_INTERVAL", "5"))
MAX_BATCH = int(os.getenv("KSHETRA_BATCH_SIZE", "50"))
DRAIN_TIMEOUT = 30.0  # seconds allowed to drain on SIGTERM

# Extract API key embedded as URL username (https://{key}@host/path → Bearer {key})
_parsed_dsn = urlparse(DSN)
if _parsed_dsn.username:
    _dsn_host = _parsed_dsn.hostname or ""
    _dsn_netloc = f"{_dsn_host}:{_parsed_dsn.port}" if _parsed_dsn.port else _dsn_host
    CLEAN_DSN = _parsed_dsn._replace(netloc=_dsn_netloc).geturl()
    API_KEY = _parsed_dsn.username
else:
    CLEAN_DSN = DSN
    API_KEY = ""


def _init_db(path: str) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS events (
            id      INTEGER PRIMARY KEY AUTOINCREMENT,
            payload TEXT NOT NULL,
            ts      REAL NOT NULL DEFAULT (unixepoch('now', 'subsec'))
        )
    """)
    conn.commit()
    return conn


async def _handle_client(
    reader: asyncio.StreamReader,
    writer: asyncio.StreamWriter,
    db: sqlite3.Connection,
) -> None:
    """Receive one newline-delimited JSON event, write to SQLite, then ack."""
    try:
        data = await asyncio.wait_for(reader.readline(), timeout=1.0)
        if data and data.strip():
            db.execute("INSERT INTO events (payload) VALUES (?)", (data.decode().strip(),))
            db.commit()
            writer.write(b"ok\n")
            await writer.drain()
    except TimeoutError:
        pass
    except Exception:
        log.debug("Client handler error", exc_info=True)
    finally:
        try:
            writer.close()
            await writer.wait_closed()
        except Exception:
            pass


async def _flush_batch(db: sqlite3.Connection) -> int:
    """Flush up to MAX_BATCH events to the DSN. Returns count flushed, or -1 on error."""
    rows = db.execute(
        "SELECT id, payload FROM events ORDER BY id LIMIT ?", (MAX_BATCH,)
    ).fetchall()
    if not rows:
        return 0

    events: list[dict] = []
    bad_ids: list[int] = []
    for row_id, payload in rows:
        try:
            events.append(json.loads(payload))
        except json.JSONDecodeError:
            bad_ids.append(row_id)

    # Remove unparseable rows immediately
    if bad_ids:
        db.execute(f"DELETE FROM events WHERE id IN ({','.join('?' * len(bad_ids))})", bad_ids)
        db.commit()

    if not events:
        return 0

    try:
        headers = {"Content-Type": "application/json"}
        if API_KEY:
            headers["Authorization"] = f"Bearer {API_KEY}"
        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.post(
                CLEAN_DSN,
                json={"events": events},
                headers=headers,
            )
            resp.raise_for_status()
        # Only delete after confirmed 2xx
        good_ids = [r[0] for r in rows if r[0] not in bad_ids]
        db.execute(f"DELETE FROM events WHERE id IN ({','.join('?' * len(good_ids))})", good_ids)
        db.commit()
        log.info("Flushed %d events", len(events))
        return len(events)
    except Exception as exc:
        log.warning("Flush failed (%s) — events retained in SQLite buffer", exc)
        return -1


async def _flush_loop(db: sqlite3.Connection) -> None:
    delay = FLUSH_INTERVAL
    while True:
        await asyncio.sleep(delay)
        result = await _flush_batch(db)
        # Exponential backoff on consecutive failures, reset on success
        delay = FLUSH_INTERVAL if result >= 0 else min(delay * 2, 300.0)


async def _drain(db: sqlite3.Connection) -> None:
    """Flush all buffered events synchronously (called on SIGTERM)."""
    log.info("Draining buffer before shutdown…")
    deadline = asyncio.get_event_loop().time() + DRAIN_TIMEOUT
    while asyncio.get_event_loop().time() < deadline:
        result = await _flush_batch(db)
        if result == 0:
            break
        if result < 0:
            await asyncio.sleep(2.0)
    remaining = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    if remaining:
        log.warning("Exiting with %d unflushed events in SQLite buffer", remaining)
    else:
        log.info("Buffer drained cleanly")


async def main() -> None:
    if not DSN:
        log.error("KSHETRA_DSN is not set — collector cannot forward events. Exiting.")
        sys.exit(1)

    db = _init_db(BUFFER_DB)
    log.info(
        "Collector ready  socket=%s  buffer=%s  dsn=%s…",
        SOCKET_PATH, BUFFER_DB, DSN[:40],
    )

    # Remove a stale socket from a previous run
    sock = Path(SOCKET_PATH)
    if sock.exists():
        sock.unlink()

    loop = asyncio.get_event_loop()

    def _on_sigterm() -> None:
        asyncio.create_task(_drain(db)).add_done_callback(lambda _: sys.exit(0))

    loop.add_signal_handler(signal.SIGTERM, _on_sigterm)

    server = await asyncio.start_unix_server(
        lambda r, w: _handle_client(r, w, db),
        path=SOCKET_PATH,
    )
    log.info("Listening on %s", SOCKET_PATH)

    async with server:
        await asyncio.gather(
            server.serve_forever(),
            _flush_loop(db),
        )


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-8s %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )
    asyncio.run(main())
