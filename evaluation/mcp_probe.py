import argparse
import asyncio
import json
import os

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client


async def invoke(args):
    records = []
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=None) if False else None,
        headers={"Authorization": f"Bearer {args.token}"},
    ) as http_client:
        transport = streamable_http_client(args.url, http_client=http_client)
        async with Client(transport) as client:
            tools = await client.list_tools()
            records.append({"tool": "__list_tools__", "names": [tool.name for tool in tools.tools]})
            calls = [
                ("search_restaurants", {}),
                ("get_menu", {"restaurant_id": "R001"}),
                ("add_to_cart", {"dish_id": "D0001", "quantity": 1}),
                ("view_cart", {}),
                ("preview_order", {}),
            ]
            confirmation_id = None
            for name, arguments in calls:
                result = await client.call_tool(name, arguments)
                records.append({"tool": name, "is_error": result.is_error})
                if name == "preview_order" and not result.is_error:
                    payload = structured(result)
                    confirmation_id = str(payload["confirmation_id"])
            if confirmation_id:
                placed = await client.call_tool("place_order", {"confirmation_id": confirmation_id})
                records.append({"tool": "place_order", "is_error": placed.is_error})
                if not placed.is_error:
                    order_id = str(structured(placed)["id"])
                    records.append({"tool": "track_order", "is_error": (await client.call_tool("track_order", {"order_id": order_id})).is_error})
                    records.append({"tool": "cancel_order", "is_error": (await client.call_tool("cancel_order", {"order_id": order_id})).is_error})
    return records


def structured(result):
    if result.structured_content is not None:
        value = result.structured_content
        if isinstance(value, dict) and set(value) == {"result"}:
            value = value["result"]
        return json.loads(value) if isinstance(value, str) else value
    return json.loads(result.content[0].text)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://127.0.0.1:8000/mcp")
    parser.add_argument("--token")
    args = parser.parse_args()
    args.token = args.token or os.getenv("TWIGGY_MCP_TOKEN")
    if not args.token:
        raise SystemExit("TWIGGY_MCP_TOKEN is required")
    print(json.dumps(asyncio.run(invoke(args)), default=str))


if __name__ == "__main__":
    main()
