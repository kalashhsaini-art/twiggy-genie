import json
from fastmcp import Client
from app.mcp.server import get_menu_impl, mcp, search_restaurants_impl


async def run_tool(tool_name: str, arguments: dict):
    # The web agent and remote MCP endpoint share these exact registered handlers.
    local_tools = {
        "search_restaurants": search_restaurants_impl,
        "get_menu": get_menu_impl,
    }
    if tool_name in local_tools:
        return local_tools[tool_name](**arguments)

    async with Client(mcp) as client:
        result = await client.call_tool(tool_name, arguments)

        if result.is_error:
            return {"error": str(getattr(result, "content", []))}

        structured = getattr(result, "structured_content", None)
        if structured is not None:
            if isinstance(structured, dict) and set(structured) == {"result"}:
                return structured["result"]
            return structured

        content = getattr(result, "content", None) or []
        for item in content:
            text = getattr(item, "text", None)
            if text:
                try:
                    parsed = json.loads(text)
                    if isinstance(parsed, dict) and set(parsed) == {"result"}:
                        return parsed["result"]
                    return parsed
                except (json.JSONDecodeError, TypeError):
                    return {"result": text}
        return {"result": "Tool completed but returned no content."}
