"""Content negotiation for text resources. Media byte ranges keep their original representation."""
import gzip

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send


def accepts_gzip(header: str) -> bool:
    qualities = {}
    for entry in header.split(","):
        name, *parameters = entry.lower().strip().split(";")
        if name.strip() not in {"gzip", "identity", "*"}:
            continue
        quality = 1.0
        for parameter in parameters:
            key, _, value = parameter.strip().partition("=")
            if key.strip() == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        qualities[name.strip()] = quality if 0 <= quality <= 1 else 0.0
    gzip_quality = qualities.get("gzip", qualities.get("*", 0.0))
    return gzip_quality > 0 and gzip_quality >= qualities.get("identity", 0.0)


class StudyJsonCompression:
    """Compress bounded, complete JSON reads off the application event loop."""
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "GET":
            await self.app(scope, receive, send)
            return
        path = scope["path"].split("/")
        if len(path) < 3 or path[1] != "api" or path[2] not in {"words", "examples", "decks", "review", "reading", "arcade"}:
            await self.app(scope, receive, send)
            return
        request = Headers(scope=scope)
        selected = "range" not in request and accepts_gzip(request.get("accept-encoding", ""))
        start: Message | None = None

        async def send_response(message: Message) -> None:
            nonlocal start
            if message["type"] == "http.response.start":
                start = message
                return
            if start is not None:
                headers = MutableHeaders(scope=start)
                if "cache-control" not in headers:
                    headers["Cache-Control"] = "private, no-cache"
                body = message.get("body", b"")
                if (message["type"] == "http.response.body" and not message.get("more_body")
                        and start["status"] == 200 and headers.get("content-type", "").split(";")[0] == "application/json"
                        and "content-encoding" not in headers and 1024 <= len(body) <= 2 * 1024**2):
                    headers.add_vary_header("Accept-Encoding")
                    if selected:
                        compressed = await run_in_threadpool(gzip.compress, body, compresslevel=4, mtime=0)
                        if len(compressed) < len(body):
                            headers["Content-Encoding"] = "gzip"
                            headers["Content-Length"] = str(len(compressed))
                            message = {**message, "body": compressed}
                await send(start)
                start = None
            await send(message)

        await self.app(scope, receive, send_response)
