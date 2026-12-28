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
BACKUP = PROJECT / "backups" / f"v41-runtime-lifecycle-{STAMP}"
REPORT = Path(__file__).with_suffix(".txt")

BASELINES = {
    "src/rigby2d_agent/mcp_runtime.py":
        "e0be94cf049d328b943167bfcd31b55fe6dbef755266f52f7e933ed8605bd99a",
    "src/rigby2d_agent/tool_execution_loop.py":
        "a682e0b0375cfa67d7583f27b6749e7000d1cb279587bd9a56f705ffaf34c106",
    "tests/test_v41_runtime_contract.py":
        "a4bb87ae6699223853374527cb1c4516db8e5e7b53b427b2c0f03c04501d94bb",
}

report = []

def log(value=""):
    report.append(str(value))
    print(value)

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one anchor, found {count}"
        )
    return source.replace(old, new, 1)

def run(args, label):
    log(f"\n===== {label} =====")
    result = subprocess.run(
        args, cwd=str(PROJECT), text=True,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT
    )
    log(result.stdout)
    log(f"EXIT_CODE={result.returncode}")
    if result.returncode:
        raise RuntimeError(f"{label} failed: {result.returncode}")

def rollback():
    log("\n===== AUTO ROLLBACK =====")
    for rel in BASELINES:
        shutil.copy2(BACKUP / rel, PROJECT / rel)
    for rel, expected in BASELINES.items():
        actual = sha(PROJECT / rel)
        log(f"ROLLBACK {rel}: {actual} expected={expected}")
        if actual != expected:
            raise RuntimeError(f"Rollback hash mismatch: {rel}")

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    log("RIGBY2D V4.1 RUNTIME LIFECYCLE FIX")
    log(f"PROJECT={PROJECT}")
    log(f"BACKUP={BACKUP}")
    log(f"REPORT={REPORT}")

    for rel, expected in BASELINES.items():
        actual = sha(PROJECT / rel)
        log(f"BASELINE {rel}: {actual}")
        if actual != expected:
            raise RuntimeError(f"Baseline mismatch: {rel}")

    BACKUP.mkdir(parents=True, exist_ok=False)
    for rel in BASELINES:
        target = BACKUP / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PROJECT / rel, target)

    (BACKUP / "SHA256.json").write_text(
        json.dumps(
            {rel: sha(BACKUP / rel) for rel in BASELINES},
            indent=2
        ),
        encoding="utf-8"
    )
    log("BACKUP_CREATED=YES")

    try:
        runtime_path = PROJECT / "src/rigby2d_agent/mcp_runtime.py"
        source = runtime_path.read_text(encoding="utf-8")

        old_close = '''    async def close(self):
        if self._stack is not None:
            await self._stack.aclose()

        self._stack = None
        self.session = None
        self.tools.clear()
'''
        new_close = '''    async def close(self):
        async with self._tools_lock:
            if self._stack is not None:
                await self._stack.aclose()

            self._stack = None
            self.session = None
            self.tools.clear()
'''
        source = replace_once(
            source, old_close, new_close, "close lifecycle lock"
        )

        old_return = '''            print(f"[MCP] 工具缓存完成：{len(candidate)} 个")
            return copy.deepcopy(list(candidate.values()))
'''
        new_return = '''            print(f"[MCP] 工具缓存完成：{len(candidate)} 个")
            return copy.deepcopy(candidate)
'''
        source = replace_once(
            source, old_return, new_return, "refresh_tools return contract"
        )
        runtime_path.write_text(source, encoding="utf-8", newline="\n")

        test_path = PROJECT / "tests/test_v41_runtime_contract.py"
        tests = test_path.read_text(encoding="utf-8")

        additions = '''

@pytest.mark.asyncio
async def test_refresh_tools_preserves_dictionary_return_contract():
    runtime = runtime_with([tool()])
    result = await runtime.refresh_tools()

    assert isinstance(result, dict)
    assert list(result) == ["inspect_project"]
    assert result["inspect_project"]["inputSchema"] == SCHEMA


@pytest.mark.asyncio
async def test_close_waits_for_inflight_runtime_lock():
    runtime = runtime_with([tool()])
    await runtime.refresh_tools()

    await runtime._tools_lock.acquire()
    close_task = asyncio.create_task(runtime.close())

    try:
        await asyncio.sleep(0)
        assert not close_task.done()
    finally:
        runtime._tools_lock.release()

    await close_task
    assert runtime.session is None
    assert runtime.tools == {}
'''
        if "test_refresh_tools_preserves_dictionary_return_contract" in tests:
            raise RuntimeError("Lifecycle tests already exist; refusing duplicate insertion")

        tests += additions
        test_path.write_text(tests, encoding="utf-8", newline="\n")

        for rel in BASELINES:
            ast.parse(
                (PROJECT / rel).read_text(encoding="utf-8"),
                filename=rel
            )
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
        for rel in BASELINES:
            log(f"{rel} {sha(PROJECT / rel)}")

        log("PATCH_RESULT=PASS")
        log("AUTO_ROLLBACK=NO")
        log("GIT_INDEX=NOT_TOUCHED")
        log(f"BACKUP={BACKUP}")

    except Exception:
        log("\nPATCH_RESULT=FAIL")
        log(traceback.format_exc())
        rollback()
        log("AUTO_ROLLBACK=YES")
        raise
    finally:
        REPORT.write_text("\n".join(report) + "\n", encoding="utf-8")

if __name__ == "__main__":
    try:
        main()
    except Exception:
        sys.exit(1)
