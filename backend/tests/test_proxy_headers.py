from __future__ import annotations

import asyncio
import unittest

from uvicorn.middleware.proxy_headers import ProxyHeadersMiddleware


class ProxyHeadersTest(unittest.TestCase):
    def _forwarded_client(self, peer: str, forwarded: str) -> tuple[str, int]:
        observed: list[tuple[str, int]] = []

        async def app(scope, receive, send) -> None:  # type: ignore[no-untyped-def]
            observed.append(scope["client"])

        middleware = ProxyHeadersMiddleware(app, trusted_hosts="172.30.255.10")
        scope = {
            "type": "http",
            "client": (peer, 43120),
            "headers": [(b"x-forwarded-for", forwarded.encode())],
        }
        asyncio.run(middleware(scope, None, None))
        return observed[0]

    def test_untrusted_peer_cannot_override_the_client_address(self) -> None:
        self.assertEqual(
            ("172.30.255.3", 43120),
            self._forwarded_client("172.30.255.3", "203.0.113.25"),
        )

    def test_trusted_proxy_forwards_the_client_address(self) -> None:
        self.assertEqual(
            ("198.51.100.10", 0),
            self._forwarded_client("172.30.255.10", "198.51.100.10"),
        )


if __name__ == "__main__":
    unittest.main()
