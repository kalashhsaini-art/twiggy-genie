"""Exercise the deployed Streamable HTTP endpoint with a separate MCP client."""
import asyncio
import os

from fastmcp import Client


REQUIRED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "update_cart_item",
    "remove_from_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


async def main() -> None:
    url = os.environ["TWIGGY_MCP_URL"]
    token = os.environ["TWIGGY_MCP_TOKEN"]
    async with Client(url, auth=token) as client:
        tools = await client.list_tools()
        names = {tool.name for tool in tools}
        missing = REQUIRED_TOOLS - names
        if missing:
            raise AssertionError(f"MCP server is missing tools: {sorted(missing)}")
        result = await client.call_tool(
            "search_restaurants", {"city": "Delhi", "query": ""}
        )
        if result.is_error:
            raise AssertionError(f"Remote MCP tool call failed: {result.content}")
        print(f"PASS: Streamable HTTP client discovered {len(names)} tools and called search_restaurants")


if __name__ == "__main__":
    asyncio.run(main())
