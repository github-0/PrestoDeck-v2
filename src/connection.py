"""HTTPS requests over a connection that stays open between them.

Opening an HTTPS connection stalls the Presto for about 0.2-0.4 s of encryption maths (measured up to 1.5 s), plus
up to ~0.8 s for the address lookup when it isn't cached. Nothing else runs meanwhile, not even touch. aiohttp opens a new one for every request, so the Spotify API and the cover server each get one Connection
that is reused, and only opened again after the server has closed it."""
import time

import uasyncio as asyncio


class Connection:
    def __init__(self, host):
        self.host = host
        self.reader = self.writer = None
        self.used_at = 0  # time.time() of the last request
        self.lock = asyncio.Lock()  # one request at a time

    def is_open(self):
        return self.writer is not None

    def close(self):
        if self.writer:
            self.writer.close()
        self.reader = self.writer = None

    async def request(self, method, path, headers=None, body=None):
        """Sends a request. Returns (status, headers with lower-case names, body bytes).
        Callers set a time limit with asyncio.wait_for()."""
        async with self.lock:
            self.used_at = time.time()
            try:
                return await self._request(method, path, headers or {}, body)
            except BaseException:  # also a time limit's cancellation, after which the connection's state is unknown
                self.close()
                raise

    async def _request(self, method, path, headers, body):
        lines = ["{} {} HTTP/1.1".format(method, path), "Host: " + self.host]
        lines += ["{}: {}".format(name, value) for name, value in headers.items()]
        if body is not None:
            body = body.encode() if isinstance(body, str) else body
            lines.append("Content-Length: {}".format(len(body)))
        request = ("\r\n".join(lines) + "\r\n\r\n").encode() + (body or b"")
        for _ in range(2):
            reused = self.is_open()
            if not reused:
                print("Opening a connection to", self.host)
                self.reader, self.writer = await asyncio.open_connection(self.host, 443, ssl=True)
            try:
                self.writer.write(request)
                await self.writer.drain()
                status_line = await self.reader.readline()
            except OSError:
                if not reused:
                    raise
                status_line = b""
            if status_line:
                return await self._read_response(method, status_line)
            # The server closed the connection while it was idle, before it read the request. Send it again.
            self.close()
            if not reused:
                break
        raise OSError("{} closed the connection".format(self.host))

    async def _read_response(self, method, status_line):
        status = int(status_line.split()[1])
        headers = {}
        while True:
            line = await self.reader.readline()
            if line in (b"\r\n", b""):
                break
            name, _, value = line.decode().partition(":")
            headers[name.strip().lower()] = value.strip()
        if method == "HEAD" or status in (204, 304) or status < 200:
            body = b""
        elif "chunked" in headers.get("transfer-encoding", ""):
            chunks = []
            while True:
                size = int((await self.reader.readline()).split(b";")[0], 16)
                if size:
                    chunks.append(await self.reader.readexactly(size))
                await self.reader.readline()  # the line break after the chunk
                if not size:
                    break
            body = b"".join(chunks)
        elif "content-length" in headers:
            body = await self.reader.readexactly(int(headers["content-length"]))
        else:
            body = await self.reader.read(-1)  # the body ends where the server closes the connection
            headers["connection"] = "close"
        if headers.get("connection", "").lower() == "close":
            self.close()
        return status, headers, body
