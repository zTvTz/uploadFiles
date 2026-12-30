import os
import sys
import json
import hashlib
import asyncio
import traceback
import inspect
from pathlib import Path
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
WORKSPACE = Path(r"D:\AIProjects\RigbyProjects")
DEMO_ROOT = WORKSPACE / "TestCharacter_AgentDemo_20261230-151148"
DEMO_PSD = DEMO_ROOT / "Character.psd"
DEMO_PROJECT = DEMO_ROOT / "Output" / "Character.rigby"

SOURCE_PROJECT = WORKSPACE / "TestCharacter" / "Output" / "Character.rigby"

EXPECTED_PSD_SHA256 = "e6d69686a7a1d058abd0ca345e405cfd864aaec5cea05ebfb51033c03ea1b8f3"
EXPECTED_PROJECT_SHA256 = "1d57f78e7a76e3e441fa0f0d58b61b74687dad8f049a779af2432b374303f30c"

OUTPUT_DIR = Path(r"D:\杂物\uploadFiles")
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")
REPORT = OUTPUT_DIR / f"rigby2d-psd-rigging-result-{STAMP}.json"
AUDIT = OUTPUT_DIR / f"rigby2d-psd-rigging-audit-{STAMP}.jsonl"

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def inventory(root):
    result = {}
    for p in root.rglob("*"):
        if p.is_file():
            try:
                result[str(p.relative_to(root))] = sha256(p)
            except OSError:
                result[str(p.relative_to(root))] = "UNREADABLE"
    return result

def write_report(data):
    REPORT.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8"
    )

def progress(message):
    print(f"\n{message}", flush=True)

async def main():
    for p in (DEMO_PSD, DEMO_PROJECT, SOURCE_PROJECT):
        if not p.is_file():
            raise FileNotFoundError(f"必要文件不存在：{p}")

    progress("[1/7] 检查演示副本和原始项目")
    psd_before = sha256(DEMO_PSD)
    demo_project_before = sha256(DEMO_PROJECT)
    source_project_before = sha256(SOURCE_PROJECT)

    if psd_before != EXPECTED_PSD_SHA256:
        raise RuntimeError(
            "演示 PSD 哈希与检查报告不一致，停止执行，避免覆盖用户后续修改。"
        )
    if demo_project_before != EXPECTED_PROJECT_SHA256:
        raise RuntimeError(
            "演示项目文件哈希与上次失败报告不一致，停止执行。"
        )
    if source_project_before != EXPECTED_PROJECT_SHA256:
        raise RuntimeError(
            "原始项目文件哈希发生变化，停止执行。"
        )

    before_inventory = inventory(DEMO_ROOT)
    print(f"[检查通过] PSD: {DEMO_PSD}", flush=True)
    print(f"[检查通过] Rigby 项目: {DEMO_PROJECT}", flush=True)

    progress("[2/7] 强制使用本地 Qwen 模型")
    os.environ["RIGBY_MODEL_USAGE_POLICY"] = "local_only"
    os.environ["RIGBY_LOCAL_ENABLED"] = "true"
    os.environ["RIGBY_CLOUD_ENABLED"] = "false"
    os.environ["RIGBY_LOCAL_BASE_URL"] = "http://127.0.0.1:8080/v1"
    os.environ["RIGBY_LOCAL_MODEL_ID"] = "Qwen3-8B-Local"
    os.environ["RIGBY_LOCAL_TIMEOUT"] = "600"
    os.environ["RIGBY_MODEL_AUDIT_PATH"] = str(AUDIT)

    sys.path.insert(0, str(PROJECT / "src"))

    from rigby2d_agent.model_runtime_config import (
        build_model_tier_coordinator_from_env,
    )
    from rigby2d_agent.mcp_runtime import MCPRuntime
    from rigby2d_agent.tool_retriever import ToolRetriever
    from rigby2d_agent.task_understanding import TaskUnderstanding
    from rigby2d_agent.dynamic_planner import DynamicPlanner
    from rigby2d_agent.task_verifier import TaskVerifier
    from rigby2d_agent.execution_controller import ExecutionController
    from rigby2d_agent.tool_execution_loop import ToolExecutionLoop

    progress("[3/7] 初始化本地模型")
    coordinator = build_model_tier_coordinator_from_env()

    if coordinator.local_endpoint is None:
        raise RuntimeError("LOCAL_ONLY 模式没有可用的本地模型端点。")
    if coordinator.cloud_endpoint is not None:
        raise RuntimeError("检测到云端模型端点，拒绝继续。")

    healthy = await coordinator.local_endpoint.client.health_check()
    if not healthy:
        raise RuntimeError("本地 llama-server 健康检查失败。")

    print("[模型] Qwen3-8B-Local，LOCAL_ONLY，超时 600 秒", flush=True)

    class ProgressToolExecutionLoop(ToolExecutionLoop):
        def __init__(self, *args, event_callback=None, **kwargs):
            async def callback(event, tool_call):
                name = getattr(tool_call, "name", "<unknown>")
                arguments = getattr(tool_call, "arguments", {})
                keys = list(arguments.keys()) if isinstance(arguments, dict) else []
                labels = {
                    "started": "开始",
                    "succeeded": "成功",
                    "failed": "失败",
                }
                print(
                    f"[工具 {labels.get(event, event)}] {name} "
                    f"(参数字段: {', '.join(keys)})",
                    flush=True,
                )
                if event_callback is not None:
                    result = event_callback(event, tool_call)
                    if inspect.isawaitable(result):
                        await result

            super().__init__(
                *args,
                event_callback=callback,
                **kwargs,
            )

    progress("[4/7] 连接 Rigby2D 工具")
    result_data = None

    async with MCPRuntime() as runtime:
        tools = runtime.list_tools()
        print(f"[MCP] 已连接，可用工具数量：{len(tools)}", flush=True)

        understanding = TaskUnderstanding(
            coordinator,
            temperature=0.1,
            max_output_tokens=1400,
        )
        planner = DynamicPlanner(
            coordinator,
            temperature=0.1,
            max_output_tokens=1600,
        )
        retriever = ToolRetriever(default_top_k=8, min_score=20)
        verifier = TaskVerifier(runtime)

        controller = ExecutionController(
            llm_client=coordinator,
            mcp_runtime=runtime,
            tool_retriever=retriever,
            task_understanding=understanding,
            dynamic_planner=planner,
            task_verifier=verifier,
            max_steps=8,
            max_replans=1,
            top_k=8,
            max_rounds_per_step=6,
            max_tool_calls_per_step=12,
            allow_project_edits=True,
            allow_destructive_actions=True,
            temperature=0.1,
            max_output_tokens=1800,
        )

        # 通过现有执行循环工厂接入实时工具事件，不修改 Agent 源码。
        controller.execution_loop_factory = ProgressToolExecutionLoop

        task = f"""
对这个 Rigby2D 测试角色执行一次 PSD 自动绑骨演示。

PSD 输入文件：
{DEMO_PSD}

Rigby2D 项目文件：
{DEMO_PROJECT}

目标：
把 PSD 角色导入或处理为 Rigby2D 可用的角色结构，
建立合理的骨骼，并将角色对应图层或网格绑定到骨骼。

执行要求：
1. 首先检查 PSD 图层结构、角色部件和现有 Rigby2D 项目结构。
2. 根据 PSD 的实际图层和部件安排骨骼，不要凭空假设角色结构。
3. 优先使用 Rigby2D 当前提供的 PSD 导入、骨骼创建、网格绑定等工具。
4. 如果已有角色结构可以复用，应优先复用。
5. 不删除 PSD 图层，不删除现有骨骼、插槽、皮肤或动画。
6. 不覆盖原始 TestCharacter 项目；所有写入仅限当前 AgentDemo 演示副本。
7. 不修改 Character.psd 原文件本身。
8. 不要猜测不存在的工具或参数。如果当前工具不支持 PSD 绑骨，
   停止并说明缺少的具体能力。
9. 完成后重新读取项目结构并执行可用的项目验证。
10. 明确报告实际完成了哪些骨骼和绑定操作，哪些未完成。
11. 不要把仅生成计划或文字说明说成已经绑骨成功。

这是用户授权的测试副本编辑任务。
"""

        progress("[5/7] Agent 开始理解 PSD 绑骨任务")
        print("[提示] 模型生成过程也会显示在 llama-server 窗口。", flush=True)

        report = await controller.run(
            task,
            project_path=str(DEMO_PROJECT),
        )
        result_data = report.to_dict()

    progress("[6/7] 检查执行结果和文件变化")
    psd_after = sha256(DEMO_PSD)
    demo_project_after = sha256(DEMO_PROJECT)
    source_project_after = sha256(SOURCE_PROJECT)
    after_inventory = inventory(DEMO_ROOT)

    changed = []
    added = []
    deleted = []
    for name in sorted(set(before_inventory) | set(after_inventory)):
        if name not in before_inventory:
            added.append(name)
        elif name not in after_inventory:
            deleted.append(name)
        elif before_inventory[name] != after_inventory[name]:
            changed.append(name)

    payload = {
        "result": result_data,
        "demo_root": str(DEMO_ROOT),
        "psd_file": str(DEMO_PSD),
        "project_file": str(DEMO_PROJECT),
        "psd_sha256_before": psd_before,
        "psd_sha256_after": psd_after,
        "demo_project_sha256_before": demo_project_before,
        "demo_project_sha256_after": demo_project_after,
        "source_project_sha256_before": source_project_before,
        "source_project_sha256_after": source_project_after,
        "original_project_unchanged": (
            source_project_before == source_project_after
        ),
        "psd_unchanged": psd_before == psd_after,
        "changed_files": changed,
        "added_files": added,
        "deleted_files": deleted,
        "model_policy": "local_only",
        "cloud_enabled": False,
        "local_timeout_seconds": 600,
        "project_edits_enabled": True,
        "destructive_actions_enabled": True,
    }
    write_report(payload)

    progress("[7/7] 演示执行报告")
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    print(f"\n结果报告：{REPORT}", flush=True)

    if not payload["original_project_unchanged"]:
        raise RuntimeError("原始项目文件哈希发生变化，请停止后续操作。")

    return payload

try:
    asyncio.run(main())
except Exception as exc:
    failure = {
        "status": "FAILED",
        "error": str(exc),
        "traceback": traceback.format_exc(),
        "timestamp": datetime.now().isoformat(),
    }
    try:
        write_report(failure)
    except Exception:
        pass
    print(json.dumps(failure, ensure_ascii=False, indent=2), flush=True)
    print(f"失败报告：{REPORT}", flush=True)
    raise