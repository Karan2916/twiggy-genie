from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client


class MCPClientFactory:
    def __init__(
        self,
        endpoint: str,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self.endpoint = endpoint
        self.transport = transport

    @asynccontextmanager
    async def connect(self, bearer_token: str) -> AsyncGenerator[Client, None]:
        async with httpx2.AsyncClient(
            headers={"Authorization": f"Bearer {bearer_token}"},
            transport=self.transport,
        ) as http_client:
            transport = streamable_http_client(
                self.endpoint, http_client=http_client
            )
            async with Client(transport) as client:
                yield client
