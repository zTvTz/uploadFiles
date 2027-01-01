import os
import sys
import json
import hashlib
import asyncio
import traceback
from pathlib import Path
from datetime import datetime, timezone

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
PROJECT_FILE = Path(r"D:\AIProjects\RigbyProjects\TestCharacter_AgentDemo_20261230-151148\Output\Character.rigby")
PSD_FILE = Path(r"D:\AIProjects\RigbyProjects\TestCharacter_AgentDemo_20261230-151148\Character.psd")
REPORT_PATH = Path(os.environ["RIGBY_TEST_REPORT"])
DIALOGUE_PATH = Path(os.environ["RIGBY_DIALOGUE_LOG_PATH"])
AUDIT_PATH = Path(os.environ["RIGBY_MODEL_AUDIT_PATH"])

os.environ["RIGBY_MODEL_USAGE_POLICY"] = "local_only"
os.environ["RIGBY_LOCAL_ENABLED"] = "true"
os.environ["RIGBY_CLOUD_ENABLED"] = "false"
os.environ["RIGBY_LOCAL_BASE_URL"] = "http://127.0.0.1:8080/v1"
os.environ["RIGBY_LOCAL_MODEL_ID"] = "Qwen3-8B-Local"
os.environ["RIGBY_LOCAL_TIMEOUT"] = "600"
os.environ["RIGBY_DIALOGUE_CONSOLE"] = "true"

sys.path.insert(0, str(PROJECT / "src"))

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def save_report(data):
    REPORT_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )

async def main():
    result = {
        "started_at": datetime.now(timezone.utc).isoformat(),
        "project_file": str(PROJECT_FILE),
        "psd_file": str(PSD_FILE),
        "model_policy": "local_only",
        "model_id": "Qwen3-8B-Local",
        "permissions": {
            "allow_project_edits": False,
            "allow_destructive_actions": False,
        },
        "status": "not_started",
    }

    before = {
        "rigby_sha256": sha256(PROJECT_FILE),
        "psd_sha256": sha256(PSD_FILE),
    }
    result["before"] = before

    runtime = None
    try:
        from rigby2d_agent.model_runtime_config import (
            build_model_tier_coordinator_from_env,
        )
        from rigby2d_agent.mcp_runtime import MCPRuntime
        from rigby2d_agent.task_understanding import TaskDefinition
        from rigby2d_agent.dynamic_planner import DynamicPlanner
        from rigby2d_agent.tool_retriever import ToolRetriever
        from rigby2d_agent.task_verifier import TaskVerifier
        from rigby2d_agent.execution_controller import ExecutionController
        from rigby2d_agent.task_state import TaskStateStore

        print("[1/6] 初始化本地模型协调器")
        llm = build_model_tier_coordinator_from_env()

        print("[2/6] 连接 MCP")
        runtime = MCPRuntime()
        await runtime.connect()
        tools = runtime.list_tools()
        result["mcp_tool_count"] = len(tools)
        print("[MCP] 工具数量：", len(tools))

        print("[3/6] 构造只读任务定义")
        task_data = {
            "schema_version": "1.0",
            "original_request": (
                "只读检查这个 Rigby2D 项目，概括项目结构、骨骼层级、"
                "插槽信息和动画概况。不得修改、导出、删除或覆盖任何文件。"
            ),
            "goal": (
                "Inspect the Rigby2D project and summarize its structure, "
                "rig hierarchy, slots, and animation inventory without edits."
            ),
            "scope": [
                str(PROJECT_FILE),
                "Project structure",
                "Rig and bone hierarchy",
                "Slots and attachments",
                "Animation inventory",
            ],
            "constraints": [
                "Read-only inspection only.",
                "Do not modify project files.",
                "Do not create, delete, export, or overwrite files.",
                "Use only tools permitted by the local read-only permission policy.",
                "When a tool result is stored, use read_tool_result to retrieve only required fields and paginated slices.",
            ],
            "expected_artifacts": [
                "A concise project inspection summary.",
                "A summary of the rig and animation inventory.",
            ],
            "acceptance_criteria": [
                "The report is based on actual MCP inspection results.",
                "No project or PSD file is modified.",
            ],
            "risk_level": "low",
            "allowed_operations": [
                "inspect",
            ],
            "clarification_required": False,
            "clarification_questions": [],
        }
        task = TaskDefinition.from_dict(task_data)

        print("[4/6] 初始化规划器和工具检索器")
        planner = DynamicPlanner(
            llm,
            temperature=0.1,
            max_output_tokens=1400,
        )
        retriever = ToolRetriever(
            default_top_k=5,
            min_score=20,
        )
        verifier = TaskVerifier(runtime)

        print("[5/6] 启动 Agent，只读权限")
        state_root = PROJECT.parent / "Rigby2D-Agent-runtime"
        task_state_store = TaskStateStore(state_root / "task_state")
        result["task_state_directory"] = str(task_state_store.directory)
        result["tool_result_directory"] = str(state_root / "tool_results")
        controller = ExecutionController(
            llm_client=llm,
            mcp_runtime=runtime,
            tool_retriever=retriever,
            task_understanding=None,
            dynamic_planner=planner,
            task_verifier=verifier,
            task_state_store=task_state_store,
            max_steps=6,
            max_replans=1,
            top_k=5,
            max_rounds_per_step=8,
            max_tool_calls_per_step=8,
            allow_project_edits=False,
            allow_destructive_actions=False,
            temperature=0.1,
            max_output_tokens=1400,
        )

        task_id = "readonly-inspection-" + datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        result["task_id"] = task_id
        report = await controller.run(
            task,
            project_path=str(PROJECT_FILE),
            task_id=task_id,
        )

        report_data = report.to_dict()
        result["execution_report"] = report_data
        result["agent_status"] = report_data.get("status")
        result["execution_status"] = report_data.get("execution_status")
        result["tool_calls"] = report_data.get("tool_calls")
        result["steps"] = report_data.get("steps")
        result["errors"] = report_data.get("errors")
        result["warnings"] = report_data.get("warnings")
        result["status"] = "completed" if report_data.get("status") == "completed" else "agent_not_completed"

        print("[6/6] Agent 执行结束")

    except Exception as exc:
        result["status"] = "exception"
        result["exception"] = repr(exc)
        result["traceback"] = traceback.format_exc()
        print("[ERROR]", repr(exc))

    finally:
        if runtime is not None:
            try:
                await runtime.close()
            except Exception as exc:
                result["mcp_close_error"] = repr(exc)

        after = {
            "rigby_sha256": sha256(PROJECT_FILE),
            "psd_sha256": sha256(PSD_FILE),
        }
        result["after"] = after
        result["files_unchanged"] = before == after
        result["dialogue_log"] = str(DIALOGUE_PATH)
        result["model_audit"] = str(AUDIT_PATH)
        result["finished_at"] = datetime.now(timezone.utc).isoformat()
        save_report(result)

        print("\n========== FINAL RESULT ==========")
        print("STATUS:", result["status"])
        print("AGENT_STATUS:", result.get("agent_status"))
        print("TOOL_CALLS:", result.get("tool_calls"))
        print("FILES_UNCHANGED:", result["files_unchanged"])
        print("REPORT:", REPORT_PATH)
        print("DIALOGUE:", DIALOGUE_PATH)
        print("MODEL_AUDIT:", AUDIT_PATH)

if __name__ == "__main__":
    asyncio.run(main())
