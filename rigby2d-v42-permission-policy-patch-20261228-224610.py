from pathlib import Path
import hashlib
import os
import re
import shutil
import subprocess
import sys
import traceback
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
BACKUP_ROOT = PROJECT / "backups"
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
BACKUP = BACKUP_ROOT / f"v42-permission-policy-{STAMP}"
REPORT = Path(sys.argv[1])

EXPECTED = {
    "src/rigby2d_agent/tool_execution_loop.py":
        "a682e0b0375cfa67d7583f27b6749e7000d1cb279587bd9a56f705ffaf34c106",
    "src/rigby2d_agent/task_verifier.py":
        "5be9343c4d28014e13d77a939daa22feb71ea72eb842265c54613df2e08b1ba5",
    "tests/test_tool_execution_loop.py":
        "b63e7e2a19f03cf181f4f36c5096dbfdec c14a6ef39b7c81298e8a7d2716d89c".replace(" ", ""),
    "tests/test_task_verifier.py":
        "77b556132889a0f08fb685fad29f3d5e027ac53f5f9392e0a3dab1079246f3f7",
}

NEW_FILE = "src/rigby2d_agent/tool_permissions.py"
TARGETS = list(EXPECTED) + [NEW_FILE]

report = []
originals = {}
written = []
committed = False

def log(value=""):
    report.append(str(value))

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read_text(path):
    data = path.read_bytes()
    bom = data.startswith(b"\xef\xbb\xbf")
    raw = data[3:] if bom else data
    text = raw.decode("utf-8")
    newline = "\r\n" if "\r\n" in text else "\n"
    return data, text.replace("\r\n", "\n").replace("\r", "\n"), bom, newline

def write_text(path, text, bom, newline):
    output = text.replace("\n", newline).encode("utf-8")
    if bom:
        output = b"\xef\xbb\xbf" + output
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(output)

def replace_once(text, old, new, label):
    count = text.count(old)
    if count != 1:
        raise RuntimeError(f"{label}: expected exactly one anchor, found {count}")
    return text.replace(old, new, 1)

def replace_function(text, start_marker, end_marker, replacement, label):
    start = text.find(start_marker)
    if start < 0:
        raise RuntimeError(f"{label}: start marker not found")
    end = text.find(end_marker, start + len(start_marker))
    if end < 0:
        raise RuntimeError(f"{label}: end marker not found")
    return text[:start] + replacement + "\n\n" + text[end:]

def run(command, label):
    log(f"\n--- {label} ---")
    log("COMMAND: " + " ".join(str(x) for x in command))
    result = subprocess.run(
        command,
        cwd=str(PROJECT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log(result.stdout)
    if result.stderr:
        log("STDERR:")
        log(result.stderr)
    log(f"EXIT_CODE={result.returncode}")
    if result.returncode != 0:
        raise RuntimeError(f"{label} failed with exit code {result.returncode}")

try:
    log("RIGBY2D V4.2 LOCAL PERMISSION POLICY PATCH")
    log("PROJECT=" + str(PROJECT))
    log("BACKUP=" + str(BACKUP))
    log("SCOPE=AGENT_ONLY")
    log("")

    # Validate exact baseline before touching anything.
    for relative, expected_hash in EXPECTED.items():
        path = PROJECT / relative
        if not path.is_file():
            raise RuntimeError(f"Missing target: {relative}")
        data = path.read_bytes()
        actual = sha(data)
        log(f"BASELINE {relative} SHA256={actual}")
        if actual != expected_hash:
            raise RuntimeError(
                f"Baseline hash mismatch for {relative}; no source changes made."
            )

    new_path = PROJECT / NEW_FILE
    if new_path.exists():
        raise RuntimeError(f"New module already exists; refusing overwrite: {NEW_FILE}")

    # Snapshot exact bytes and create backup before patching.
    BACKUP.mkdir(parents=True, exist_ok=False)
    for relative in EXPECTED:
        path = PROJECT / relative
        data = path.read_bytes()
        originals[relative] = data
        backup_path = BACKUP / relative
        backup_path.parent.mkdir(parents=True, exist_ok=True)
        backup_path.write_bytes(data)

    log("\nBACKUP_CREATED=YES")

    readonly = [
        "inspect_project",
        "describe_rig",
        "describe_animation",
        "sample_pose",
        "validate_project",
        "detect_parts",
        "map_bones",
        "world_to_local",
        "lint_animations",
        "lint_state_machines",
    ]

    mutating = [
        "convert_project",
        "export_defold_model",
        "export_sprite_sheet",
        "add_bone",
        "set_bone_setup",
        "add_animation",
        "set_bone_key",
        "delete_bone_key",
        "set_attachment_key",
        "set_event_key",
        "add_constraint",
        "set_constraint",
        "delete_constraint",
        "set_constraint_key",
        "set_ik_target_key",
        "add_skin",
        "delete_skin",
        "duplicate_attachment",
        "make_mesh",
        "auto_weight",
        "set_weights",
        "smooth_weights",
        "bake_physics",
        "add_turn",
        "set_turn",
        "set_turn_key",
        "shape_turn_side",
        "delete_turn",
        "add_slot_group",
        "set_slot_group",
        "delete_slot_group",
        "batch_edit",
        "set_workspace",
        "set_output",
        "save_pose",
        "apply_pose",
        "delete_pose",
        "add_face_control",
        "set_face_control",
        "delete_face_control",
        "add_audio_track",
        "set_audio_track",
        "remove_audio_track",
        "lip_sync",
        "rename_bone",
        "rename_animation",
        "delete_animation",
        "set_slot",
        "set_film_effects",
        "set_layer_effects",
        "set_emitter",
        "autorig",
        "import_aseprite",
        "retarget_animation",
        "add_actor",
        "add_clip",
        "remove_clip",
        "set_actor",
        "set_layer_depth",
        "run_script",
    ]

    if len(readonly) != 10 or len(set(readonly)) != 10:
        raise RuntimeError("Readonly tool inventory count/uniqueness assertion failed.")
    if len(mutating) != 60 or len(set(mutating)) != 60:
        raise RuntimeError("Mutating tool inventory count/uniqueness assertion failed.")
    if set(readonly) & set(mutating):
        raise RuntimeError("Permission inventory contains overlapping tool names.")

    permissions_source = '''"""Trusted local permission policy for registered Rigby2D MCP tools."""

READ_ONLY_TOOL_NAMES = frozenset({
    "inspect_project",
    "describe_rig",
    "describe_animation",
    "sample_pose",
    "validate_project",
    "detect_parts",
    "map_bones",
    "world_to_local",
    "lint_animations",
    "lint_state_machines",
})

MUTATING_TOOL_NAMES = frozenset({
    "convert_project",
    "export_defold_model",
    "export_sprite_sheet",
    "add_bone",
    "set_bone_setup",
    "add_animation",
    "set_bone_key",
    "delete_bone_key",
    "set_attachment_key",
    "set_event_key",
    "add_constraint",
    "set_constraint",
    "delete_constraint",
    "set_constraint_key",
    "set_ik_target_key",
    "add_skin",
    "delete_skin",
    "duplicate_attachment",
    "make_mesh",
    "auto_weight",
    "set_weights",
    "smooth_weights",
    "bake_physics",
    "add_turn",
    "set_turn",
    "set_turn_key",
    "shape_turn_side",
    "delete_turn",
    "add_slot_group",
    "set_slot_group",
    "delete_slot_group",
    "batch_edit",
    "set_workspace",
    "set_output",
    "save_pose",
    "apply_pose",
    "delete_pose",
    "add_face_control",
    "set_face_control",
    "delete_face_control",
    "add_audio_track",
    "set_audio_track",
    "remove_audio_track",
    "lip_sync",
    "rename_bone",
    "rename_animation",
    "delete_animation",
    "set_slot",
    "set_film_effects",
    "set_layer_effects",
    "set_emitter",
    "autorig",
    "import_aseprite",
    "retarget_animation",
    "add_actor",
    "add_clip",
    "remove_clip",
    "set_actor",
    "set_layer_depth",
    "run_script",
})


def is_read_only_tool(name: object) -> bool:
    """Return whether a name is explicitly trusted as read-only."""
    return isinstance(name, str) and name in READ_ONLY_TOOL_NAMES


def is_tool_permitted(
    name: object,
    *,
    allow_project_edits: bool,
    allow_destructive_actions: bool,
) -> bool:
    """Authorize only names in the local inventory, never remote annotations."""
    if is_read_only_tool(name):
        return True

    if not isinstance(name, str) or name not in MUTATING_TOOL_NAMES:
        return False

    return allow_project_edits and allow_destructive_actions
'''

    if len(readonly) + len(mutating) != 70:
        raise RuntimeError("Expected 70 registered tools.")

    # Patch ToolExecutionLoop.
    relative = "src/rigby2d_agent/tool_execution_loop.py"
    path = PROJECT / relative
    _, text, bom, newline = read_text(path)

    text = replace_once(
        text,
        "from rigby2d_agent.mcp_runtime import MCPRuntime, MCPRuntimeError",
        "from rigby2d_agent.tool_permissions import is_tool_permitted\n"
        "from rigby2d_agent.mcp_runtime import MCPRuntime, MCPRuntimeError",
        "ToolExecutionLoop permission import",
    )

    old_permission = '''    @staticmethod
    def _permission_allowed(
        tool: Mapping[str, Any],
        *,
        allow_project_edits: bool,
        allow_destructive_actions: bool,
    ) -> bool:
        "Fail closed unless runtime annotations prove permission."
        annotations = tool.get("annotations")
        if not isinstance(annotations, Mapping):
            return False

        read_only = annotations.get("readOnlyHint")
        destructive = annotations.get("destructiveHint")
        if not isinstance(read_only, bool) or not isinstance(destructive, bool):
            return False
        if read_only:
            return destructive is False
        if destructive:
            return allow_project_edits and allow_destructive_actions
        return allow_project_edits'''

    new_permission = '''    @staticmethod
    def _permission_allowed(
        tool: Mapping[str, Any],
        *,
        allow_project_edits: bool,
        allow_destructive_actions: bool,
    ) -> bool:
        """Authorize from the trusted local tool inventory, not MCP annotations."""
        return is_tool_permitted(
            tool.get("name"),
            allow_project_edits=allow_project_edits,
            allow_destructive_actions=allow_destructive_actions,
        )'''

    text = replace_once(text, old_permission, new_permission, "ToolExecutionLoop permission method")
    text = replace_once(
        text,
        "missing or insufficient MCP annotations/permissions.",
        "tool is not trusted by the local permission policy or required permissions are disabled.",
        "ToolExecutionLoop denial message",
    )
    write_text(path, text, bom, newline)
    written.append(relative)

    # Patch TaskVerifier.
    relative = "src/rigby2d_agent/task_verifier.py"
    path = PROJECT / relative
    _, text, bom, newline = read_text(path)

    text = replace_once(
        text,
        "from rigby2d_agent.mcp_runtime import WORKSPACE",
        "from rigby2d_agent.mcp_runtime import WORKSPACE\n"
        "from rigby2d_agent.tool_permissions import is_read_only_tool",
        "TaskVerifier permission import",
    )

    old_readonly = '''    @staticmethod
    def _read_only(tool: Mapping[str, Any]) -> bool:
        annotations = tool.get("annotations")

        if not isinstance(annotations, Mapping):
            return False

        return (
            annotations.get("readOnlyHint") is True
            and annotations.get("destructiveHint") is False
        )'''

    new_readonly = '''    @staticmethod
    def _read_only(tool: Mapping[str, Any]) -> bool:
        """Trust only the local read-only tool inventory."""
        return is_read_only_tool(tool.get("name"))'''

    text = replace_once(text, old_readonly, new_readonly, "TaskVerifier read-only method")
    text = replace_once(
        text,
        "拒绝调用非只读或缺少只读标记的工具：{name}",
        "拒绝调用本地权限名单之外的验收工具：{name}",
        "TaskVerifier warning",
    )
    text = replace_once(
        text,
        "工具没有明确的 readOnlyHint=True 标记。",
        "工具不在本地可信只读工具名单中。",
        "TaskVerifier skipped message",
    )
    write_text(path, text, bom, newline)
    written.append(relative)

    # Patch ToolExecutionLoop tests: parameterize tool name and call name.
    relative = "tests/test_tool_execution_loop.py"
    path = PROJECT / relative
    _, text, bom, newline = read_text(path)

    text = replace_once(
        text,
        "def retrieval(annotations=READ_ONLY):",
        'def retrieval(name="inspect_project", annotations=READ_ONLY):',
        "retrieval helper signature",
    )
    text = replace_once(
        text,
        '"name": "inspect_project",\n                "description": "Inspect project.",',
        '"name": name,\n                "description": "Inspect project.",',
        "retrieval helper tool name",
    )
    text = replace_once(
        text,
        'def call(call_id="call_1", path="Character.psd"):',
        'def call(call_id="call_1", path="Character.psd", name="inspect_project"):',
        "tool call helper signature",
    )
    text = replace_once(
        text,
        '        name="inspect_project",\n        arguments={"path": path},',
        '        name=name,\n        arguments={"path": path},',
        "tool call helper name",
    )

    start_marker = "@pytest.mark.asyncio\nasync def test_write_tool_is_blocked_by_default():"
    end_marker = "@pytest.mark.asyncio\nasync def test_final_answer_without_tool_calls():"

    new_tests = '''@pytest.mark.asyncio
async def test_mutating_tool_is_blocked_by_default_even_if_annotations_claim_read_only():
    llm = FakeLLM([assistant_tool(call(name="add_bone")), assistant_final()])
    mcp = FakeMCP(annotations=READ_ONLY)
    loop = ToolExecutionLoop(
        llm, mcp, retrieval(name="add_bone", annotations=READ_ONLY)
    )
    result = await loop.run("Edit project.", "Expert.")
    assert result.tool_calls_failed == 1
    assert mcp.calls == []
    tool_messages = [item for item in result.messages if item.role == "tool"]
    assert any("permission_denied" in item.content for item in tool_messages)


@pytest.mark.asyncio
async def test_mutating_tool_requires_both_local_permissions():
    llm = FakeLLM([assistant_tool(call(name="add_bone")), assistant_final()])
    mcp = FakeMCP(annotations={"readOnlyHint": False, "destructiveHint": False})
    loop = ToolExecutionLoop(
        llm,
        mcp,
        retrieval(name="add_bone", annotations=READ_ONLY),
        allow_project_edits=True,
        allow_destructive_actions=False,
    )
    result = await loop.run("Edit project.", "Expert.")
    assert result.tool_calls_failed == 1
    assert mcp.calls == []


@pytest.mark.asyncio
async def test_mutating_tool_runs_only_when_both_local_permissions_are_enabled():
    annotations = {"readOnlyHint": True, "destructiveHint": False}
    llm = FakeLLM([assistant_tool(call(name="add_bone")), assistant_final()])
    mcp = FakeMCP(annotations=annotations)
    loop = ToolExecutionLoop(
        llm,
        mcp,
        retrieval(name="add_bone", annotations=annotations),
        allow_project_edits=True,
        allow_destructive_actions=True,
    )
    result = await loop.run("Edit project.", "Expert.")
    assert result.tool_calls_succeeded == 1
    assert len(mcp.calls) == 1


@pytest.mark.asyncio
async def test_read_only_tool_ignores_spoofed_destructive_annotations():
    annotations = {"readOnlyHint": False, "destructiveHint": True}
    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = FakeMCP(annotations=annotations)
    loop = ToolExecutionLoop(llm, mcp, retrieval(annotations=annotations))
    result = await loop.run("Inspect project.", "Expert.")
    assert result.tool_calls_succeeded == 1
    assert len(mcp.calls) == 1


@pytest.mark.asyncio
async def test_read_only_tool_does_not_require_annotations():
    llm = FakeLLM([assistant_tool(call()), assistant_final()])
    mcp = FakeMCP(annotations=None)
    loop = ToolExecutionLoop(llm, mcp, retrieval())
    result = await loop.run("Inspect.", "Expert.")
    assert result.tool_calls_succeeded == 1
    assert len(mcp.calls) == 1


def test_unknown_tool_is_denied_by_local_permission_policy():
    assert ToolExecutionLoop._permission_allowed(
        {"name": "future_unregistered_tool", "annotations": READ_ONLY},
        allow_project_edits=True,
        allow_destructive_actions=True,
    ) is False


'''

    text = replace_function(
        text,
        start_marker,
        end_marker,
        new_tests.rstrip(),
        "ToolExecutionLoop permission test block",
    )
    write_text(path, text, bom, newline)
    written.append(relative)

    # Patch TaskVerifier tests: annotations must neither grant nor revoke trust.
    relative = "tests/test_task_verifier.py"
    path = PROJECT / relative
    _, text, bom, newline = read_text(path)

    start_marker = "@pytest.mark.asyncio\nasync def test_tool_without_read_only_annotation_is_never_called(tmp_path):"
    end_marker = "@pytest.mark.asyncio\nasync def test_tool_exception_does_not_report_success(tmp_path):"

    new_tests = '''@pytest.mark.asyncio
async def test_annotations_cannot_deny_trusted_read_only_tools(tmp_path):
    project = tmp_path / "Character.rigby"
    project.write_text("test", encoding="utf-8")

    runtime = FakeRuntime(
        annotations={
            "validate_project": {},
            "inspect_project": {"readOnlyHint": False, "destructiveHint": True},
        }
    )

    result = await TaskVerifier(runtime).verify(
        "Inspect project",
        str(project),
    )

    assert result["status"] == "passed"
    assert {name for name, _ in runtime.calls} == {
        "validate_project",
        "inspect_project",
    }


def test_task_verifier_uses_local_tool_names_not_annotations():
    assert TaskVerifier._read_only({
        "name": "inspect_project",
        "annotations": {"readOnlyHint": False, "destructiveHint": True},
    }) is True

    assert TaskVerifier._read_only({
        "name": "add_bone",
        "annotations": READ_ONLY,
    }) is False

    assert TaskVerifier._read_only({
        "name": "unregistered_tool",
        "annotations": READ_ONLY,
    }) is False


'''

    text = replace_function(
        text,
        start_marker,
        end_marker,
        new_tests.rstrip(),
        "TaskVerifier permission test block",
    )
    write_text(path, text, bom, newline)
    written.append(relative)

    # Create the shared local permission module.
    new_path.parent.mkdir(parents=True, exist_ok=True)
    new_path.write_text(permissions_source, encoding="utf-8", newline="\n")
    written.append(NEW_FILE)

    # Validate the generated inventory by importing it.
    sys.path.insert(0, str(PROJECT / "src"))
    from rigby2d_agent.tool_permissions import (
        READ_ONLY_TOOL_NAMES,
        MUTATING_TOOL_NAMES,
        is_read_only_tool,
        is_tool_permitted,
    )

    assert len(READ_ONLY_TOOL_NAMES) == 10
    assert len(MUTATING_TOOL_NAMES) == 60
    assert len(READ_ONLY_TOOL_NAMES | MUTATING_TOOL_NAMES) == 70
    assert is_read_only_tool("inspect_project")
    assert not is_read_only_tool("add_bone")
    assert is_tool_permitted(
        "add_bone",
        allow_project_edits=True,
        allow_destructive_actions=True,
    )
    assert not is_tool_permitted(
        "add_bone",
        allow_project_edits=True,
        allow_destructive_actions=False,
    )
    assert not is_tool_permitted(
        "unknown_tool",
        allow_project_edits=True,
        allow_destructive_actions=True,
    )

    log("\nPATCH_APPLIED=YES")
    log("PERMISSION_INVENTORY=10_READ_ONLY + 60_MUTATING")
    log("MCP_ANNOTATIONS_USED_FOR_AUTHORIZATION=NO")

    python = PROJECT / ".venv" / "Scripts" / "python.exe"
    run(
        [str(python), "-m", "pytest", "-q",
         "tests/test_tool_execution_loop.py",
         "tests/test_task_verifier.py"],
        "TARGETED TESTS",
    )

    run(
        [str(python), "-m", "pytest", "-q"],
        "FULL TEST SUITE",
    )

    run(
        ["git", "diff", "--check", "--",
         "src/rigby2d_agent/tool_permissions.py",
         "src/rigby2d_agent/tool_execution_loop.py",
         "src/rigby2d_agent/task_verifier.py",
         "tests/test_tool_execution_loop.py",
         "tests/test_task_verifier.py"],
        "GIT DIFF CHECK",
    )

    log("\n--- FINAL TARGET HASHES ---")
    for relative in TARGETS:
        path = PROJECT / relative
        if path.exists():
            log(f"{relative} SHA256={sha(path.read_bytes())}")
        else:
            log(f"{relative} MISSING")

    committed = True
    log("\nRESULT=SUCCESS")
    log("ROLLBACK=NOT_REQUIRED")

except Exception as exc:
    log("\nRESULT=FAILED")
    log(f"ERROR={type(exc).__name__}: {exc}")
    log(traceback.format_exc())

    # Restore only the four pre-existing target files.
    for relative, data in originals.items():
        try:
            (PROJECT / relative).write_bytes(data)
            log(f"RESTORED={relative}")
        except Exception as restore_error:
            log(f"RESTORE_FAILED={relative}: {restore_error}")

    # Remove only the newly created module from this patch attempt.
    if NEW_FILE in written:
        try:
            path = PROJECT / NEW_FILE
            if path.exists():
                path.unlink()
                log(f"REMOVED_NEW_FILE={NEW_FILE}")
        except Exception as remove_error:
            log(f"REMOVE_FAILED={NEW_FILE}: {remove_error}")

    log("ROLLBACK=ATTEMPTED")

finally:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("REPORT=" + str(REPORT))
    print("BACKUP=" + str(BACKUP))
    print("RESULT=" + ("SUCCESS" if committed else "FAILED"))