from pathlib import Path
import ast
import hashlib
import json
import shutil
import subprocess
import sys
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUT = Path(r"D:\杂物\uploadFiles")
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
BACKUP = PROJECT / "backups" / f"v41-runtime-cache-{STAMP}"
REPORT = OUT / f"rigby2d-v41-runtime-cache-{STAMP}.txt"

FILES = {
    "src/rigby2d_agent/mcp_runtime.py":
        "8aea30586f15c8ab96b546d58037feb4a3a42173ec3ace962192d4fa81941abc",
    "src/rigby2d_agent/tool_execution_loop.py":
        "09760817d5ea31bd48ed171fc97724582f3cd587a77df5bc8066fe6c0076743f",
}
NEW_TEST = PROJECT / "tests" / "test_v41_runtime_contract.py"
changed = []
report = []

def log(s=""):
    report.append(str(s))
    print(s)

def sha(p):
    h = hashlib.sha256()
    with p.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one anchor, found {count}")
    return text.replace(old, new, 1)

def write_text(path, content):
    path.write_text(content, encoding="utf-8", newline="\n")
    changed.append(path)

def run(cmd, label):
    log(f"\n===== {label} =====")
    p = subprocess.run(
        cmd, cwd=str(PROJECT), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    log(p.stdout)
    log(f"EXIT_CODE={p.returncode}")
    if p.returncode:
        raise RuntimeError(f"{label} failed with exit code {p.returncode}")

def rollback():
    log("\n===== AUTO ROLLBACK =====")
    for rel in FILES:
        src = BACKUP / rel
        dst = PROJECT / rel
        if src.exists():
            shutil.copy2(src, dst)
    if NEW_TEST.exists():
        NEW_TEST.unlink()
    for rel, expected in FILES.items():
        actual = sha(PROJECT / rel)
        original = sha(BACKUP / rel)
        log(f"ROLLBACK {rel}: {actual} expected_backup={original}")
        if actual != original:
            raise RuntimeError(f"Rollback hash mismatch: {rel}")

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    log("RIGBY2D V4.1 RUNTIME CACHE PATCH")
    log(f"PROJECT={PROJECT}")
    log(f"BACKUP={BACKUP}")
    log(f"REPORT={REPORT}")

    if NEW_TEST.exists():
        raise RuntimeError(f"Refusing to overwrite existing test: {NEW_TEST}")

    for rel, expected in FILES.items():
        p = PROJECT / rel
        actual = sha(p)
        log(f"BASELINE {rel}: {actual}")
        if actual != expected:
            raise RuntimeError(f"Baseline hash mismatch: {rel}")

    BACKUP.mkdir(parents=True, exist_ok=False)
    for rel in FILES:
        src = PROJECT / rel
        dst = BACKUP / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    (BACKUP / "SHA256.json").write_text(
        json.dumps({rel: sha(BACKUP / rel) for rel in FILES},
                   indent=2, ensure_ascii=False),
        encoding="utf-8"
    )
    log("BACKUP_CREATED=YES")

    try:
        runtime_path = PROJECT / "src/rigby2d_agent/mcp_runtime.py"
        text = runtime_path.read_text(encoding="utf-8")

        text = replace_once(
            text,
            "import argparse\nimport asyncio\nimport json\n",
            "import argparse\nimport asyncio\nimport copy\nimport json\n",
            "runtime imports"
        )
        text = replace_once(
            text,
            "from mcp.client.stdio import stdio_client\n",
            "from mcp.client.stdio import stdio_client\n"
            "from jsonschema import Draft202012Validator\n",
            "runtime schema import"
        )
        text = replace_once(
            text,
            "        self.session = None\n"
            "        self.tools = {}\n"
            "        self._stack = None\n",
            "        self.session = None\n"
            "        self.tools = {}\n"
            "        self._stack = None\n"
            "        self._tools_lock = asyncio.Lock()\n",
            "runtime lock initialization"
        )

        old_refresh = '''    async def refresh_tools(self):
        if self.session is None:
            raise MCPRuntimeError("MCP 尚未连接")

        response = await self.session.list_tools()

        self.tools = {}

        for tool in response.tools:
            data = self._to_dict(tool)

            name = data.get("name")

            if not name:
                raise MCPRuntimeError(
                    "发现没有名称的 MCP 工具"
                )

            self.tools[name] = data

        print(
            f"[MCP] 工具缓存完成：{len(self.tools)} 个"
        )

        return self.tools

    def list_tools(self):
        return [
            dict(tool)
            for tool in self.tools.values()
        ]

    def get_tool(self, name):
        tool = self.tools.get(name)

        if tool is None:
            raise MCPRuntimeError(
                f"不存在 MCP 工具：{name}"
            )

        return dict(tool)

    async def call_tool(self, name, arguments=None):
        if self.session is None:
            raise MCPRuntimeError("MCP 尚未连接")

        if name not in self.tools:
            raise MCPRuntimeError(
                f"不存在 MCP 工具：{name}"
            )

        if arguments is None:
            arguments = {}

        if not isinstance(arguments, dict):
            raise TypeError(
                "工具参数必须是 JSON 对象（Python dict）"
            )

        # 确保参数可以序列化为 JSON
        try:
            json.dumps(arguments, ensure_ascii=False)
        except (TypeError, ValueError) as exc:
            raise TypeError(
                f"工具参数不是有效 JSON：{exc}"
            ) from exc

        print(f"[MCP] 正在调用：{name}")

        result = await self.session.call_tool(
            name=name,
            arguments=arguments,
        )

        data = self._to_dict(result)

        output = {
            "tool": name,
            "isError": bool(data.get("isError", False)),
            "content": data.get("content", []),
        }

        structured = data.get("structuredContent")

        if structured is not None:
            output["structuredContent"] = structured

        if output["isError"]:
            raise MCPRuntimeError(
                "MCP 工具执行失败："
                + json.dumps(
                    output,
                    ensure_ascii=False,
                    default=str,
                )
            )

        return output
'''
        new_refresh = '''    async def refresh_tools(self):
        if self.session is None:
            raise MCPRuntimeError("MCP 尚未连接")

        async with self._tools_lock:
            candidate = {}

            try:
                response = await self.session.list_tools()
                discovered = response.tools
                for tool in discovered:
                    data = copy.deepcopy(self._to_dict(tool))
                    name = data.get("name")

                    if not isinstance(name, str) or not name.strip():
                        raise MCPRuntimeError("发现没有有效名称的 MCP 工具")
                    if name in candidate:
                        raise MCPRuntimeError(f"发现重复的 MCP 工具名称：{name}")

                    schema = data.get("inputSchema")
                    if not isinstance(schema, dict):
                        raise MCPRuntimeError(
                            f"MCP 工具 {name!r} 缺少有效 inputSchema"
                        )
                    if schema.get("type") != "object":
                        raise MCPRuntimeError(
                            f"MCP 工具 {name!r} 的 inputSchema 根类型必须为 object"
                        )

                    try:
                        Draft202012Validator.check_schema(schema)
                    except Exception as exc:
                        raise MCPRuntimeError(
                            f"MCP 工具 {name!r} 的 inputSchema 无效：{exc}"
                        ) from exc

                    candidate[name] = data
            except MCPRuntimeError:
                raise
            except Exception as exc:
                raise MCPRuntimeError(
                    f"MCP 工具发现或校验失败：{type(exc).__name__}: {exc}"
                ) from exc

            # Publish only after the complete candidate snapshot is valid.
            self.tools = candidate

            print(f"[MCP] 工具缓存完成：{len(candidate)} 个")
            return copy.deepcopy(list(candidate.values()))

    def list_tools(self):
        return copy.deepcopy(list(self.tools.values()))

    def get_tool(self, name):
        tool = self.tools.get(name)
        if tool is None:
            raise MCPRuntimeError(f"不存在 MCP 工具：{name}")
        return copy.deepcopy(tool)

    async def call_tool(self, name, arguments=None, *, expected_schema=None):
        async with self._tools_lock:
            if self.session is None:
                raise MCPRuntimeError("MCP 尚未连接")

            current = self.tools.get(name)
            if current is None:
                raise MCPRuntimeError(f"不存在 MCP 工具：{name}")

            if expected_schema is not None:
                if current.get("inputSchema") != expected_schema:
                    raise MCPRuntimeError(
                        f"MCP 工具 {name!r} 的 schema 已变化，拒绝执行"
                    )

            if arguments is None:
                arguments = {}

            if not isinstance(arguments, dict):
                raise TypeError("工具参数必须是 JSON 对象（Python dict）")

            try:
                json.dumps(arguments, ensure_ascii=False, allow_nan=False)
            except (TypeError, ValueError) as exc:
                raise TypeError(f"工具参数不是有效 JSON：{exc}") from exc

            print(f"[MCP] 正在调用：{name}")
            result = await self.session.call_tool(
                name=name,
                arguments=arguments,
            )

            data = self._to_dict(result)
            output = {
                "tool": name,
                "isError": bool(data.get("isError", False)),
                "content": data.get("content", []),
            }

            structured = data.get("structuredContent")
            if structured is not None:
                output["structuredContent"] = structured

            if output["isError"]:
                raise MCPRuntimeError(
                    "MCP 工具执行失败："
                    + json.dumps(output, ensure_ascii=False, default=str)
                )

            return output
'''
        text = replace_once(text, old_refresh, new_refresh, "runtime refresh/access/call block")
        write_text(runtime_path, text)

        loop_path = PROJECT / "src/rigby2d_agent/tool_execution_loop.py"
        loop_text = loop_path.read_text(encoding="utf-8")
        loop_text = replace_once(
            loop_text,
            "from rigby2d_agent.mcp_runtime import MCPRuntimeError\n",
            "from rigby2d_agent.mcp_runtime import MCPRuntime, MCPRuntimeError\n",
            "execution loop runtime import"
        )
        loop_text = replace_once(
            loop_text,
            '''        self.tools = tuple(
            ToolSpec(
                name=item["name"],
                description=item.get("description", ""),
                input_schema=item["inputSchema"],
            )
            for item in retrieval["selected"]
        )
''',
            '''        self.tools = tuple(
            ToolSpec(
                name=item["name"],
                description=item.get("description", ""),
                input_schema=item["inputSchema"],
            )
            for item in retrieval["selected"]
        )
        self._schemas_by_name = {
            item.name: item.input_schema for item in self.tools
        }
''',
            "execution loop schema snapshot"
        )
        loop_text = replace_once(
            loop_text,
            '''                    if runtime_tool.get("name") != tool_call.name:
                        raise ToolPermissionError("Runtime tool definition name mismatch.")
                    if not self._permission_allowed(
''',
            '''                    if runtime_tool.get("name") != tool_call.name:
                        raise ToolPermissionError("Runtime tool definition name mismatch.")

                    expected_schema = self._schemas_by_name.get(tool_call.name)
                    runtime_schema = runtime_tool.get("inputSchema")
                    if runtime_schema is not None and runtime_schema != expected_schema:
                        raise ToolExecutionError(
                            f"Runtime schema drift detected for {tool_call.name!r}; "
                            "tool execution was blocked."
                        )

                    if not self._permission_allowed(
''',
            "execution loop schema drift check"
        )
        loop_text = replace_once(
            loop_text,
            '''                    result = await self.mcp_runtime.call_tool(
                        tool_call.name,
                        dict(tool_call.arguments),
                    )
''',
            '''                    if isinstance(self.mcp_runtime, MCPRuntime):
                        result = await self.mcp_runtime.call_tool(
                            tool_call.name,
                            dict(tool_call.arguments),
                            expected_schema=expected_schema,
                        )
                    else:
                        result = await self.mcp_runtime.call_tool(
                            tool_call.name,
                            dict(tool_call.arguments),
                        )
''',
            "execution loop guarded runtime invocation"
        )
        write_text(loop_path, loop_text)

        test_source = r'''import asyncio
from types import SimpleNamespace

import pytest

from rigby2d_agent.mcp_runtime import MCPRuntime, MCPRuntimeError


SCHEMA = {
    "type": "object",
    "properties": {"path": {"type": "string"}},
    "required": ["path"],
    "additionalProperties": False,
}


class FakeSession:
    def __init__(self, tools):
        self.tools = tools
        self.calls = []

    async def list_tools(self):
        if isinstance(self.tools, Exception):
            raise self.tools
        return SimpleNamespace(tools=self.tools)

    async def call_tool(self, *, name, arguments):
        self.calls.append((name, arguments))
        return {
            "isError": False,
            "content": [{"type": "text", "text": "ok"}],
        }


def tool(name="inspect_project", schema=None):
    return {
        "name": name,
        "inputSchema": schema or SCHEMA,
        "annotations": {"readOnlyHint": True, "destructiveHint": False},
    }


def runtime_with(tools):
    runtime = MCPRuntime()
    runtime.session = FakeSession(tools)
    return runtime


@pytest.mark.asyncio
async def test_refresh_rejects_duplicate_names_and_preserves_snapshot():
    runtime = runtime_with([tool()])
    await runtime.refresh_tools()
    before = runtime.list_tools()

    runtime.session.tools = [tool(), tool()]
    with pytest.raises(MCPRuntimeError, match="重复"):
        await runtime.refresh_tools()

    assert runtime.list_tools() == before


@pytest.mark.asyncio
async def test_refresh_rejects_invalid_schema_and_preserves_snapshot():
    runtime = runtime_with([tool()])
    await runtime.refresh_tools()
    before = runtime.list_tools()

    runtime.session.tools = [tool(schema={"type": "object", "properties": {"x": {"type": "not-a-type"}}})]
    with pytest.raises(MCPRuntimeError):
        await runtime.refresh_tools()

    assert runtime.list_tools() == before


@pytest.mark.asyncio
async def test_refresh_failure_preserves_snapshot():
    runtime = runtime_with([tool()])
    await runtime.refresh_tools()
    before = runtime.list_tools()

    runtime.session.tools = RuntimeError("discovery failed")
    with pytest.raises(MCPRuntimeError):
        await runtime.refresh_tools()

    assert runtime.list_tools() == before


@pytest.mark.asyncio
async def test_accessors_return_deep_copies():
    runtime = runtime_with([tool()])
    await runtime.refresh_tools()

    listed = runtime.list_tools()
    listed[0]["inputSchema"]["properties"]["path"]["type"] = "integer"
    fetched = runtime.get_tool("inspect_project")
    fetched["annotations"]["readOnlyHint"] = False

    actual = runtime.get_tool("inspect_project")
    assert actual["inputSchema"] == SCHEMA
    assert actual["annotations"]["readOnlyHint"] is True


@pytest.mark.asyncio
async def test_call_tool_schema_guard_rejects_drift_without_call():
    runtime = runtime_with([tool()])
    await runtime.refresh_tools()

    changed = {
        "type": "object",
        "properties": {"path": {"type": "integer"}},
        "required": ["path"],
    }
    runtime.tools["inspect_project"]["inputSchema"] = changed

    with pytest.raises(MCPRuntimeError, match="schema 已变化"):
        await runtime.call_tool(
            "inspect_project",
            {"path": "a.psd"},
            expected_schema=SCHEMA,
        )

    assert runtime.session.calls == []


@pytest.mark.asyncio
async def test_call_tool_accepts_matching_schema_guard():
    runtime = runtime_with([tool()])
    await runtime.refresh_tools()

    result = await runtime.call_tool(
        "inspect_project",
        {"path": "a.psd"},
        expected_schema=SCHEMA,
    )

    assert result["isError"] is False
    assert len(runtime.session.calls) == 1
'''
        write_text(NEW_TEST, test_source)

        # Syntax checks before invoking pytest.
        for rel in list(FILES) + ["tests/test_v41_runtime_contract.py"]:
            ast.parse((PROJECT / rel).read_text(encoding="utf-8"), filename=rel)
        log("AST_PARSE=PASS")

        run(
            [sys.executable, "-m", "pytest", "-q",
             "tests/test_v41_runtime_contract.py",
             "tests/test_tool_execution_loop.py",
             "tests/test_mcp_annotations.py",
             "tests/test_tool_validator.py"],
            "TARGETED TESTS"
        )
        run(
            [sys.executable, "-m", "pytest", "-q"],
            "FULL TEST SUITE"
        )
        run(
            ["git", "diff", "--check"],
            "GIT DIFF CHECK"
        )

        log("\n===== FINAL HASHES =====")
        for rel in list(FILES) + ["tests/test_v41_runtime_contract.py"]:
            log(f"{rel}  {sha(PROJECT / rel)}")

        log("PATCH_RESULT=PASS")
        log("AUTO_ROLLBACK=NO")
        log("GIT_INDEX=NOT_TOUCHED")
        log(f"BACKUP={BACKUP}")

    except Exception:
        log("\nPATCH_RESULT=FAIL")
        log(traceback.format_exc())
        if BACKUP.exists():
            rollback()
            log("AUTO_ROLLBACK=YES")
        else:
            log("AUTO_ROLLBACK=NOT_REQUIRED")
        raise
    finally:
        REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)

