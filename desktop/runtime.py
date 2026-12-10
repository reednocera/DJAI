"""Launch the existing DJ AI application inside the native macOS webview."""

from argparse import ArgumentParser
from contextlib import closing
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from io import BytesIO
from logging.handlers import RotatingFileHandler
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit
import json
import base64
import logging
import math
import os
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import wave

import uvicorn
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse

HOST = "127.0.0.1"
SESSION_COOKIE = "djai_session"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
LOGGER = logging.getLogger(__name__)


def desktop_data_dir() -> Path:
    return _directory_override("DJAI_DATA_DIR", Path.home() / "Library" / "Application Support" / "DJAI")


def desktop_log_dir() -> Path:
    return _directory_override("DJAI_LOG_DIR", Path.home() / "Library" / "Logs" / "DJAI")


def _directory_override(variable: str, default: Path) -> Path:
    value = os.environ.get(variable)
    return Path(value).expanduser().resolve() if value else default


def _matches(candidate: str, expected: str) -> bool:
    return secrets.compare_digest(candidate.encode("utf-8"), expected.encode("utf-8"))


class SessionMiddleware:
    """Scope localhost access to the window that completes the launch handshake."""

    def __init__(self, app, *, origin: str, launch_token: str):
        self.app = app
        self.origin = origin
        self.host = origin.removeprefix("http://")
        self.launch_token = launch_token
        self.session_token = secrets.token_urlsafe(32)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = Headers(scope=scope)

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                response_headers["referrer-policy"] = "no-referrer"
                response_headers["x-frame-options"] = "DENY"
            await send(message)

        if headers.getlist("host") != [self.host]:
            response = self._denied()
            await response(scope, receive, send_with_headers)
            return

        method = scope["method"]
        origin = headers.getlist("origin")
        site = headers.get("sec-fetch-site")
        if method not in SAFE_METHODS and (
            (origin and origin != [self.origin]) or site in {"same-site", "cross-site"}
        ):
            response = self._denied()
            await response(scope, receive, send_with_headers)
            return

        query_string = scope["query_string"]
        if (
            method == "GET" and scope["path"] == "/" and self.launch_token
            and len(query_string) <= 256 and site not in {"same-site", "cross-site"}
            and (not origin or origin == [self.origin])
        ):
            query = parse_qs(query_string.decode("ascii", errors="replace"))
            offered = query.get("session", [])
            if len(offered) == 1 and _matches(offered[0], self.launch_token):
                self.launch_token = ""
                response = RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"})
                response.set_cookie(SESSION_COOKIE, self.session_token, httponly=True, samesite="strict")
                await response(scope, receive, send_with_headers)
                return

        session = Request(scope).cookies.get(SESSION_COOKIE, "")
        if not _matches(session, self.session_token):
            response = self._denied()
            await response(scope, receive, send_with_headers)
            return

        await self.app(scope, receive, send_with_headers)

    @staticmethod
    def _denied() -> JSONResponse:
        return JSONResponse(
            {"detail": "Open DJ AI from its desktop window to start a session."},
            status_code=403,
            headers={"Cache-Control": "no-store"},
        )


class DesktopServer:
    """Own the loopback listener for the lifetime of the macOS window."""

    def __init__(self, data_dir: Path | None = None, startup_timeout: float = 10):
        self.data_dir = Path(data_dir).expanduser().resolve() if data_dir is not None else desktop_data_dir()
        self.startup_timeout = startup_timeout
        self._listener: socket.socket | None = None
        self._thread: Thread | None = None
        self._server: uvicorn.Server | None = None
        self._error: BaseException | None = None
        self._origin: str | None = None
        self._url: str | None = None

    @property
    def origin(self) -> str:
        if self._origin is None:
            raise RuntimeError("Start the desktop server before requesting its address.")
        return self._origin

    @property
    def url(self) -> str:
        if self._url is None:
            raise RuntimeError("Start the desktop server before requesting its launch URL.")
        return self._url

    def start(self):
        from backend.main import create_app

        if self._thread and self._thread.is_alive() and self._server and self._server.started:
            return self
        self.stop()
        self._error = None
        self.data_dir.mkdir(parents=True, exist_ok=True)
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            listener.bind((HOST, 0))
            self._listener = listener
            port = listener.getsockname()[1]
            self._origin = f"http://{HOST}:{port}"
            token = secrets.token_urlsafe(32)
            self._url = f"{self._origin}/?session={token}"
            app = SessionMiddleware(create_app(self.data_dir, allow_local_paths=True), origin=self._origin, launch_token=token)
            config = uvicorn.Config(
                app, host=HOST, port=port, http="h11", ws="none", loop="asyncio",
                proxy_headers=False, access_log=False, server_header=False, log_config=None,
                timeout_graceful_shutdown=2,
            )
            server = uvicorn.Server(config)
            self._server = server
            thread = Thread(target=self._serve, args=(server, listener), name="djai-local-server", daemon=True)
            self._thread = thread
            thread.start()

            deadline = monotonic() + self.startup_timeout
            while not server.started and thread.is_alive():
                if monotonic() >= deadline:
                    raise RuntimeError("The local DJ AI server took too long to start.")
                sleep(0.02)
            if not server.started or not thread.is_alive():
                raise RuntimeError("The local DJ AI server could not start.") from self._error
            return self
        except BaseException:
            self.stop()
            listener.close()
            raise

    def _serve(self, server: uvicorn.Server, listener: socket.socket) -> None:
        try:
            server.run(sockets=[listener])
        except BaseException as exc:
            self._error = exc
            LOGGER.exception("The local DJ AI server stopped unexpectedly.")

    def stop(self) -> None:
        if self._server:
            self._server.should_exit = True
        if self._thread and self._thread.ident is not None:
            self._thread.join(timeout=3)
            if self._thread.is_alive() and self._server:
                self._server.force_exit = True
        if self._listener:
            self._listener.close()
        self._listener = None
        self._thread = None
        self._server = None

    def __enter__(self):
        return self.start()

    def __exit__(self, _type, _error, _traceback):
        self.stop()


class _LogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return re.sub(r"([?&]session=)[A-Za-z0-9_-]+", r"\1<redacted>", super().format(record))


def _configure_logging() -> Path:
    directory = desktop_log_dir()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "djai.log"
    handler = RotatingFileHandler(path, maxBytes=2 * 1024 * 1024, backupCount=2, encoding="utf-8")
    handler.setFormatter(_LogFormatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root_logger = logging.getLogger()
    root_logger.addHandler(handler)
    root_logger.setLevel(logging.INFO)
    return path


def _configure_ffmpeg() -> None:
    if getattr(sys, "frozen", False):
        binary_directory = Path(sys._MEIPASS) / "bin"
        missing = [name for name in ("ffmpeg", "ffprobe") if not os.access(binary_directory / name, os.X_OK)]
        if missing:
            raise RuntimeError("The app bundle is missing its audio tools. Reinstall DJ AI from its original archive.")
        os.environ["PATH"] = os.pathsep.join((str(binary_directory), os.environ.get("PATH", os.defpath)))
    elif not all(shutil.which(name) for name in ("ffmpeg", "ffprobe")):
        raise RuntimeError("Install FFmpeg and FFprobe, then launch DJ AI again.")


def _show_startup_error(message: str) -> None:
    try:
        from AppKit import NSAlert, NSAlertStyleCritical

        alert = NSAlert.alloc().init()
        alert.setAlertStyle_(NSAlertStyleCritical)
        alert.setMessageText_("DJ AI could not start")
        alert.setInformativeText_(message)
        alert.runModal()
    except Exception:
        print(f"DJ AI could not start. {message}", file=sys.stderr)
        try:
            subprocess.run(
                [
                    "/usr/bin/osascript", "-e",
                    'on run argv\n display alert "DJ AI could not start" message (item 1 of argv) as critical\n end run',
                    message,
                ],
                check=False,
                timeout=60,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass


def _smoke_test() -> None:
    """Exercise packaged resources, the session handshake, and actual audio decoding."""
    _configure_ffmpeg()
    with TemporaryDirectory(prefix="djai-desktop-smoke-") as data_dir:
        with DesktopServer(Path(data_dir)) as desktop:
            url = urlsplit(desktop.url)
            with closing(HTTPConnection(url.hostname, url.port, timeout=15)) as client:
                client.request("GET", f"/?{url.query}")
                response = client.getresponse()
                response.read()
                cookie = SimpleCookie(response.getheader("Set-Cookie", ""))
                if response.status != 303 or response.getheader("Location") != "/" or SESSION_COOKIE not in cookie:
                    raise RuntimeError("The local session did not initialize.")
                headers = {"Cookie": cookie[SESSION_COOKIE].OutputString(attrs=[])}
                client.request("GET", "/", headers=headers)
                response = client.getresponse()
                html = response.read()
                if response.status != 200 or b"<!doctype html>" not in html[:100].lower():
                    raise RuntimeError("The packaged interface did not load.")
                client.request("GET", "/api/health", headers=headers)
                response = client.getresponse()
                health = json.loads(response.read())
                if response.status != 200 or health.get("ffmpeg") is not True:
                    raise RuntimeError("The audio tools failed their health check.")
                wave_data = BytesIO()
                with wave.open(wave_data, "wb") as wav:
                    wav.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
                    wav.writeframes(b"".join(
                        struct.pack("<h", round(8000 * math.sin(2 * math.pi * 220 * frame / 8000)))
                        for frame in range(16_000)
                    ))
                boundary = "djai-smoke-file"
                body = (
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"files\"; "
                    "filename=\"smoke.wav\"\r\nContent-Type: audio/wav\r\n\r\n"
                ).encode() + wave_data.getvalue() + f"\r\n--{boundary}--\r\n".encode()
                headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
                client.request("POST", "/api/import", body, headers)
                response = client.getresponse()
                imported = json.loads(response.read())
                if response.status != 200 or len(imported.get("tracks", [])) != 1 or imported.get("errors"):
                    raise RuntimeError("The packaged audio tools could not import the smoke-test WAV.")


def main(argv: list[str] | None = None) -> int:
    parser = ArgumentParser(description="Open the DJ AI macOS desktop app.")
    parser.add_argument("--smoke-test", action="store_true", help="check the local app and audio import without opening a window")
    if parser.parse_args(argv).smoke_test:
        try:
            _smoke_test()
        except Exception as exc:
            print(f"DJ AI desktop smoke test failed. {exc}", file=sys.stderr)
            return 1
        print("DJ AI desktop smoke test passed.")
        return 0

    if sys.platform != "darwin":
        print("The DJ AI desktop launcher requires macOS. Use the web app on this platform.", file=sys.stderr)
        return 1

    log_path = None
    try:
        log_path = _configure_logging()
        _configure_ffmpeg()
        import webview
        webview.settings["ALLOW_DOWNLOADS"] = True

        with DesktopServer() as desktop:
            LOGGER.info("Opening the DJ AI desktop window.")
            class FolderPicker:
                def choose_folder(self):
                    """Expose only a native picker; scanning stays in the authenticated API."""
                    selection = window.create_file_dialog(webview.FileDialog.FOLDER)
                    return str(selection[0]) if selection else None

                def choose_audio(self):
                    selection = window.create_file_dialog(
                        webview.FileDialog.OPEN, allow_multiple=False,
                        file_types=("Audio (*.mp3;*.wav;*.aiff;*.aif;*.flac)",),
                    )
                    return str(selection[0]) if selection else None

                def save_export(self, filename, encoded):
                    name = Path(str(filename)).name
                    if not name.lower().endswith(".zip") or len(name) > 160 or not isinstance(encoded, str) or len(encoded) > 14_000_000:
                        raise ValueError("Invalid export package.")
                    data = base64.b64decode(encoded, validate=True)
                    if len(data) > 10_000_000 or not data.startswith(b"PK"):
                        raise ValueError("Invalid export package.")
                    selection = window.create_file_dialog(webview.FileDialog.SAVE, save_filename=name,
                                                          file_types=("ZIP archive (*.zip)",))
                    if not selection:
                        return {"saved": False}
                    destination = Path(selection if isinstance(selection, str) else selection[0])
                    # The native Save dialog owns destination choice and overwrite confirmation.
                    destination.write_bytes(data)
                    return {"saved": True, "path": str(destination)}

            window = webview.create_window(
                "DJ AI", desktop.url, width=1440, height=960, min_size=(900, 640),
                js_api=FolderPicker(),
            )
            webview.start(gui="cocoa", private_mode=True, debug=False, http_server=False)
        return 0
    except Exception as exc:
        LOGGER.exception("DJ AI could not start.")
        message = "DJ AI could not initialize its local app."
        if isinstance(exc, RuntimeError) and str(exc).startswith(("The app bundle", "Install FFmpeg", "The local DJ AI server")):
            message = str(exc)
        if log_path is not None:
            message += f" See the diagnostic log at {log_path}."
        _show_startup_error(message)
        return 1
