import sys
import json
import asyncio
from pathlib import Path

sys.path.insert(0, r"D:\AIProjects\Rigby2D-Agent\src")

from rigby2d_agent.mcp_runtime import MCPRuntime

async def main():
    names = (
        "inspect_project",
        "describe_rig",
        "validate_project",
    )

    async with MCPRuntime() as runtime:
        print("MCP_CONNECTED=True")
        print("TOOL_COUNT={}".format(len(runtime.list_tools())))

        for name in names:
            tool = runtime.get_tool(name)
            print("\n========== {} ==========".format(name))

            if tool is None:
                print("NOT_AVAILABLE")
                continue

            print(json.dumps(
                tool,
                ensure_ascii=False,
                indent=2,
                default=str,
            ))

asyncio.run(main())
