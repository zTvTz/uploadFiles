import ast
import hashlib
import subprocess
import sys
import traceback
from datetime import datetime
from pathlib import Path

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
OUTPUT = Path(sys.argv[1])

TARGETS = {
    "src/rigby2d_agent/tool_execution_loop.py":
        "079bf4b9373041c9f1b7a43c8a7309e89d362f7fef0b56e83408afa8849c5b27",
    "tests/test_execution_controller.py":
        "a061c8b037134bcc92e51b89af4dc96719ef30cb579f26b668f9879ed1105604",
    "tests/test_local_tool_calling_integration.py":
        "584a986d2c41c2b24cdb7768b730545dfdc0e885e579417e20483454cf0f8a02",
    "tests/test_model_escalation_integration.py":
        "d25f23cf458b65598a34f45306680d9210419baeef7fc84b108b6ea69dee9a59",
    "tests/test_model_tier_integration.py":
        "2691a2f02968052e452cc63c16fec1062b6586099ea6d2a0a8fda2f1b356d0eb",
    "tests/test_tool_execution_escalation.py":
        "839687db25d8db3d0e43a49085386ec99ab117ab297885b722c029577de64c47",
    "tests/test_tool_execution_loop.py":
        "d43051a13f0eaead5a95062e9c7f6a01eafe4c402396a51d4bd6b8a2b150f157",
}

report = []
originals = {}
patched_bytes = {}
write_started = False

def emit(value=""):
    report.append(str(value))

def digest(data):
    return hashlib.sha256(data).hexdigest()

def decode_source(raw):
    bom = b"\xef\xbb\xbf" if raw.startswith(b"\xef\xbb\xbf") else b""
    decoded = raw.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in decoded else "\n"
    normalized = decoded.replace("\r\n", "\n").replace("\r", "\n")
    return normalized, bom, newline

def encode_source(text, bom, newline):
    if newline != "\n":
        text = text.replace("\n", newline)
    return bom + text.encode("utf-8")

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            "{} anchor count={}, expected exactly 1".format(label, count)
        )
    return source.replace(old, new, 1)

def run(args, label):
    emit("")
    emit("COMMAND: " + label)
    result = subprocess.run(
        args, cwd=str(PROJECT), capture_output=True,
        text=True, encoding="utf-8", errors="replace", check=False
    )
    emit("EXIT: " + str(result.returncode))
    if result.stdout:
        emit(result.stdout.rstrip())
    if result.stderr:
        emit("STDERR:")
        emit(result.stderr.rstrip())
    return result.returncode

def rollback():
    emit("")
    emit("ROLLBACK STARTED")
    failures = []
    for relative, raw in originals.items():
        try:
            path = PROJECT / relative
            path.write_bytes(raw)
            actual = digest(path.read_bytes())
            expected = TARGETS[relative]
            emit("RESTORE {} SHA256={} EXPECTED={}".format(
                relative, actual, expected
            ))
            if actual != expected:
                failures.append(relative)
        except Exception as exc:
            failures.append(relative + ": " + repr(exc))
    if failures:
        emit("ROLLBACK=FAILED")
        emit("ROLLBACK_FAILURES=" + repr(failures))
        raise RuntimeError("Rollback verification failed")
    emit("ROLLBACK=SUCCESS")

try:
    emit("RIGBY2D V4.3-A SCHEMA GUARD INTEGRATION PATCH")
    emit("TIME=" + datetime.now().isoformat(timespec="seconds"))
    emit("PROJECT=" + str(PROJECT))

    sources = {}
    boms = {}
    newlines = {}

    # 所有基线必须先通过，之后才允许修改。
    for relative, expected in TARGETS.items():
        path = PROJECT / relative
        if not path.is_file():
            raise RuntimeError("Missing target: " + relative)
        raw = path.read_bytes()
        actual = digest(raw)
        emit("BASELINE {} {}".format(relative, actual))
        if actual != expected:
            raise RuntimeError("Baseline mismatch: " + relative)
        originals[relative] = raw
        sources[relative], boms[relative], newlines[relative] = decode_source(raw)

    source_rel = "src/rigby2d_agent/tool_execution_loop.py"
    controller_rel = "tests/test_execution_controller.py"
    local_rel = "tests/test_local_tool_calling_integration.py"
    escalation_rel = "tests/test_model_escalation_integration.py"
    tier_rel = "tests/test_model_tier_integration.py"
    tool_escalation_rel = "tests/test_tool_execution_escalation.py"
    loop_test_rel = "tests/test_tool_execution_loop.py"

    # 1. 生产代码：运行时 schema 缺失或不一致时 fail-closed。
    sources[source_rel] = replace_once(
        sources[source_rel],
'''                    runtime_schema = runtime_tool.get("inputSchema")
                    if runtime_schema is not None and runtime_schema != expected_schema:
                        raise ToolExecutionError(
                            f"Runtime schema drift detected for {tool_call.name!r}; "
                            "tool execution was blocked."
                        )
''',
'''                    runtime_schema = runtime_tool.get("inputSchema")
                    if (
                        not isinstance(expected_schema, Mapping)
                        or not isinstance(runtime_schema, Mapping)
                        or runtime_schema != expected_schema
                    ):
                        raise ToolExecutionError(
                            f"Runtime schema missing or drift detected for "
                            f"{tool_call.name!r}; tool execution was blocked."
                        )
''',
        "Production schema guard"
    )

    # 2. ExecutionController FakeRuntime：返回现有完整工具记录。
    sources[controller_rel] = replace_once(
        sources[controller_rel],
'''    def get_tool(self, name):
        return {"name": name, "annotations": {
            "readOnlyHint": True, "destructiveHint": False
        }}
''',
'''    def get_tool(self, name):
        return next(
            (tool for tool in self.tools if tool.get("name") == name),
            None,
        )
''',
        "ExecutionController FakeRuntime"
    )

    # 3. Local integration FakeMCP。
    sources[local_rel] = replace_once(
        sources[local_rel],
'''    def get_tool(self, name):
        return {
            "name": name,
            "annotations": READ_ONLY,
        }
''',
'''    def get_tool(self, name):
        return {
            "name": name,
            "inputSchema": make_retrieval()["selected"][0]["inputSchema"],
            "annotations": READ_ONLY,
        }
''',
        "Local integration FakeMCP"
    )

    # 4. Model escalation RecordingMCP。
    sources[escalation_rel] = replace_once(
        sources[escalation_rel],
'''        return {
            "name": name,
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
            },
        }
''',
'''        return {
            "name": name,
            "inputSchema": {
                "type": "object",
                "properties": {"path": {"type": "string"}},
                "required": ["path"],
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
            },
        }
''',
        "Model escalation RecordingMCP"
    )

    # 5. Model tier FakeMCP。
    sources[tier_rel] = replace_once(
        sources[tier_rel],
'''    def get_tool(self, name):
        assert name == "inspect_project"
        return {
            "name": name,
            "annotations": READ_ONLY,
        }
''',
'''    def get_tool(self, name):
        assert name == "inspect_project"
        return next(
            tool for tool in self.list_tools()
            if tool["name"] == name
        )
''',
        "Model tier FakeMCP"
    )

    # 6. Tool execution escalation FakeMCP。
    sources[tool_escalation_rel] = replace_once(
        sources[tool_escalation_rel],
'''    def get_tool(self, name):
        return {"name": name, "annotations": READ_ONLY}
''',
'''    def get_tool(self, name):
        return {
            "name": name,
            "inputSchema": retrieval()["selected"][0]["inputSchema"],
            "annotations": READ_ONLY,
        }
''',
        "Tool execution escalation FakeMCP"
    )

    # 7. Main ToolExecutionLoop FakeMCP。
    tests = replace_once(
        sources[loop_test_rel],
'''    def get_tool(self, name):
        return {"name": name, "annotations": self.annotations}
''',
'''    def get_tool(self, name):
        return {
            "name": name,
            "inputSchema": retrieval(name=name)["selected"][0]["inputSchema"],
            "annotations": self.annotations,
        }
''',
        "ToolExecutionLoop FakeMCP"
    )

    test_names = (
        "test_runtime_tool_missing_schema_is_blocked_before_call",
        "test_runtime_tool_schema_drift_is_blocked_before_call",
        "test_tool_execution_loop_passes_expected_schema_to_mcp_runtime",
    )
    for test_name in test_names:
        if test_name in tests:
            raise RuntimeError("Regression test already exists: " + test_name)

    additions = '''

@pytest.mark.asyncio
async def test_runtime_tool_missing_schema_is_blocked_before_call():
    class MissingSchemaMCP(FakeMCP):
        def get_tool(self, name):
            return {"name": name, "annotations": READ_ONLY}

    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = MissingSchemaMCP()
    loop = ToolExecutionLoop(llm, mcp, retrieval())

    result = await loop.run("Inspect.", "Expert.")

    assert result.tool_calls_failed == 1
    assert mcp.calls == []


@pytest.mark.asyncio
async def test_runtime_tool_schema_drift_is_blocked_before_call():
    class DriftedSchemaMCP(FakeMCP):
        def get_tool(self, name):
            schema = retrieval()["selected"][0]["inputSchema"]
            changed = {
                **schema,
                "properties": {"path": {"type": "integer"}},
            }
            return {
                "name": name,
                "inputSchema": changed,
                "annotations": READ_ONLY,
            }

    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = DriftedSchemaMCP()
    loop = ToolExecutionLoop(llm, mcp, retrieval())

    result = await loop.run("Inspect.", "Expert.")

    assert result.tool_calls_failed == 1
    assert mcp.calls == []


@pytest.mark.asyncio
async def test_tool_execution_loop_passes_expected_schema_to_mcp_runtime():
    from rigby2d_agent.mcp_runtime import MCPRuntime

    class GuardedMCP(FakeMCP, MCPRuntime):
        def __init__(self):
            FakeMCP.__init__(self)
            self.expected_schemas = []

        def get_tool(self, name):
            return {
                "name": name,
                "inputSchema": retrieval()["selected"][0]["inputSchema"],
                "annotations": READ_ONLY,
            }

        async def call_tool(self, name, arguments, *, expected_schema=None):
            self.expected_schemas.append((name, expected_schema))
            return await FakeMCP.call_tool(self, name, arguments)

    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = GuardedMCP()
    loop = ToolExecutionLoop(llm, mcp, retrieval())

    result = await loop.run("Inspect.", "Expert.")

    expected = retrieval()["selected"][0]["inputSchema"]
    assert result.tool_calls_succeeded == 1
    assert len(mcp.calls) == 1
    assert mcp.expected_schemas == [("inspect_project", expected)]
'''

    if not tests.endswith("\n"):
        tests += "\n"
    sources[loop_test_rel] = tests + additions

    # 所有文件先在内存中完成语法校验。
    for relative, source in sources.items():
        ast.parse(source, filename=relative)
        patched_bytes[relative] = encode_source(
            source, boms[relative], newlines[relative]
        )

    emit("AST_VALIDATION=SUCCESS")
    emit("PATCH_TARGET_COUNT=" + str(len(TARGETS)))

    backup_dir = (
        PROJECT / "backups" /
        ("v43a-schema-guard-integration-" +
         datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    )
    backup_dir.mkdir(parents=True, exist_ok=False)

    for relative, raw in originals.items():
        backup_file = backup_dir / Path(relative).name
        backup_file.write_bytes(raw)
        if digest(backup_file.read_bytes()) != TARGETS[relative]:
            raise RuntimeError("Backup verification failed: " + relative)

    emit("BACKUP=" + str(backup_dir))
    emit("BACKUP_VERIFICATION=SUCCESS")

    # 在首个写入之前即启用回滚保护。
    write_started = True
    for relative, raw in patched_bytes.items():
        path = PROJECT / relative
        path.write_bytes(raw)
        actual = digest(path.read_bytes())
        expected = digest(raw)
        emit("PATCHED {} SHA256={} EXPECTED={}".format(
            relative, actual, expected
        ))
        if actual != expected:
            raise RuntimeError("Post-write hash mismatch: " + relative)

    affected = [
        "tests/test_execution_controller.py",
        "tests/test_local_tool_calling_integration.py",
        "tests/test_model_escalation_integration.py",
        "tests/test_model_tier_integration.py",
        "tests/test_tool_execution_escalation.py",
        "tests/test_tool_execution_loop.py",
    ]

    if run(
        [sys.executable, "-m", "pytest", "-q"] + affected,
        "Affected V4.3-A test files"
    ) != 0:
        raise RuntimeError("Affected test files failed")

    if run(
        [sys.executable, "-m", "pytest", "-q"],
        "Full test suite"
    ) != 0:
        raise RuntimeError("Full test suite failed")

    if run(
        [
            "git", "diff", "--check", "--",
            "src/rigby2d_agent/tool_execution_loop.py",
            *affected,
        ],
        "Targeted git diff check"
    ) != 0:
        raise RuntimeError("git diff --check failed")

    emit("")
    emit("RESULT=SUCCESS")
    emit("ROLLBACK=NOT_REQUIRED")

except Exception:
    emit("")
    emit("RESULT=FAILED")
    emit(traceback.format_exc())

    if write_started and originals:
        try:
            rollback()
        except Exception:
            emit("ROLLBACK=FAILED")
            emit(traceback.format_exc())

    OUTPUT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("REPORT=" + str(OUTPUT))
    print("RESULT=FAILED")
    sys.exit(1)

OUTPUT.write_text("\n".join(report) + "\n", encoding="utf-8")
print("REPORT=" + str(OUTPUT))
print("RESULT=SUCCESS")