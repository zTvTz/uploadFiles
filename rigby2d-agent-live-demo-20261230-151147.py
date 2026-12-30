import os
import sys
import json
import shutil
import hashlib
import asyncio
import traceback
from pathlib import Path
from datetime import datetime

PROJECT = Path(r"D:\AIProjects\Rigby2D-Agent")
WORKSPACE = Path(r"D:\AIProjects\RigbyProjects")
SOURCE_FILE = WORKSPACE / "TestCharacter" / "Output" / "Character.rigby"
OUTPUT_DIR = Path(r"D:\杂物\uploadFiles")
STAMP = datetime.now().strftime("%Y%m%d-%H%M%S")

REPORT = OUTPUT_DIR / f"rigby2d-agent-live-demo-result-{STAMP}.json"
AUDIT = OUTPUT_DIR / f"rigby2d-agent-live-demo-model-audit-{STAMP}.jsonl"

def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def write_report(data):
    REPORT.write_text(
        json.dumps(data, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8"
    )

async def main():
    if not SOURCE_FILE.is_file():
        raise FileNotFoundError(f"测试文件不存在：{SOURCE_FILE}")

    demo_root = WORKSPACE / f"TestCharacter_AgentDemo_{STAMP}"
    if demo_root.exists():
        raise FileExistsError(f"演示副本已存在：{demo_root}")

    print("[1/6] 复制完整测试项目，保留原项目不变……")
    shutil.copytree(SOURCE_FILE.parent.parent, demo_root)

    demo_file = demo_root / "Output" / "Character.rigby"
    if not demo_file.is_file():
        raise FileNotFoundError(f"副本文件缺失：{demo_file}")

    original_hash = sha256(SOURCE_FILE)
    copied_hash = sha256(demo_file)
    if original_hash != copied_hash:
        raise RuntimeError("副本与原始文件 SHA256 不一致，停止执行。")

    print(f"[2/6] 演示副本：{demo_file}")

    # 强制本地模型，不允许云端回退。
    os.environ["RIGBY_MODEL_USAGE_POLICY"] = "local_only"
    os.environ["RIGBY_LOCAL_ENABLED"] = "true"
    os.environ["RIGBY_CLOUD_ENABLED"] = "false"
    os.environ["RIGBY_LOCAL_BASE_URL"] = "http://127.0.0.1:8080/v1"
    os.environ["RIGBY_LOCAL_MODEL_ID"] = "Qwen3-8B-Local"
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

    print("[3/6] 初始化本地模型并检查连接……")
    coordinator = build_model_tier_coordinator_from_env()

    if coordinator.local_endpoint is None:
        raise RuntimeError("LOCAL_ONLY 模式下没有可用的本地模型。")
    if coordinator.cloud_endpoint is not None:
        raise RuntimeError("检测到云端模型端点，拒绝继续。")

    local_provider = coordinator.local_endpoint.client
    healthy = await local_provider.health_check()
    if not healthy:
        raise RuntimeError("本地 llama-server 健康检查失败。")

    print("[4/6] 连接 Rigby2D 工具……")
    result_data = None

    async with MCPRuntime() as runtime:
        print(f"[MCP] 已连接，可用工具数量：{len(runtime.list_tools())}")

        understanding = TaskUnderstanding(
            coordinator,
            temperature=0.1,
            max_output_tokens=1200,
        )
        planner = DynamicPlanner(
            coordinator,
            temperature=0.1,
            max_output_tokens=2400,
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
            max_steps=4,
            max_replans=1,
            top_k=8,
            max_rounds_per_step=4,
            max_tool_calls_per_step=6,
            allow_project_edits=True,
            allow_destructive_actions=True,
            temperature=0.1,
            max_output_tokens=1800,
        )

        task = f"""
请对这个 Rigby2D 测试角色项目进行一次受控的实际编辑演示。

项目文件：{demo_file}

目标：制作一个简单、自然、可循环播放的待机呼吸动画，
让角色身体产生轻微的呼吸起伏。

执行要求：
1. 先读取并理解项目结构、骨骼、插槽、现有动画。
2. 优先复用现有骨骼和结构，不要重建角色。
3. 新动画使用独立名称 agent_demo_idle，避免覆盖已有动画。
4. 动作幅度保持轻微，循环自然，不要大幅改变角色造型。
5. 不删除骨骼、插槽、皮肤或现有动画。
6. 不修改项目目录之外的文件。
7. 如果当前工具无法安全完成动画制作，不要猜测工具参数或尝试破坏性操作；
   停止并明确说明缺少什么能力。
8. 完成后重新检查项目并调用项目验证工具。
9. 报告实际调用的工具、修改结果、验证结果和未完成事项。
10. 不要声称没有实际执行的操作已经完成。

这是演示副本，可以进行必要的项目编辑。
原始项目文件不得修改。
"""

        print("[5/6] 启动 Agent 执行任务……")
        report = await controller.run(
            task,
            project_path=str(demo_file),
        )

        result_data = report.to_dict()

    print("[6/6] 核对原始文件与演示副本……")
    final_original_hash = sha256(SOURCE_FILE)
    final_demo_hash = sha256(demo_file)

    payload = {
        "result": result_data,
        "source_file": str(SOURCE_FILE),
        "demo_file": str(demo_file),
        "source_sha256_before": original_hash,
        "source_sha256_after": final_original_hash,
        "demo_sha256_after": final_demo_hash,
        "original_unchanged": original_hash == final_original_hash,
        "demo_file_exists": demo_file.is_file(),
        "model_policy": "local_only",
        "cloud_enabled": False,
        "project_edits_enabled": True,
        "destructive_actions_enabled": True,
    }
    write_report(payload)

    print("")
    print("========== AGENT 演示结果 ==========")
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))
    print("")
    print(f"结果报告：{REPORT}")
    print(f"演示副本：{demo_root}")

    if not payload["original_unchanged"]:
        raise RuntimeError("警告：原始项目文件哈希发生变化。")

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
        print(f"失败报告：{REPORT}")
    except Exception:
        pass
    print(json.dumps(failure, ensure_ascii=False, indent=2))
    raise