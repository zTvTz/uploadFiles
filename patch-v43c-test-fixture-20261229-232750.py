import hashlib
import pathlib
import sys

path = pathlib.Path(sys.argv[1])
expected = "6f2f321a01478bd794fb33beac31fc51a3a4ad3d2b11f77d7af00005b2bdbfca"

raw = path.read_bytes()
if hashlib.sha256(raw).hexdigest() != expected:
    raise RuntimeError("Test file baseline changed.")

bom = raw.startswith(b"\xef\xbb\xbf")
data = raw[3:] if bom else raw
text = data.decode("utf-8")
nl = "\r\n" if b"\r\n" in raw else "\n"
text = text.replace("\r\n", "\n")

anchor = "import pytest\n"
if text.count(anchor) != 1:
    raise RuntimeError("Expected exactly one pytest import.")

module_alias = "import rigby2d_agent.task_verifier as task_verifier_module"
if module_alias in text:
    raise RuntimeError("Module alias already exists.")

fixture = '''import rigby2d_agent.task_verifier as task_verifier_module


@pytest.fixture(autouse=True)
def _use_tmp_path_as_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(
        task_verifier_module,
        "WORKSPACE",
        tmp_path,
    )


'''

text = text.replace(anchor, anchor + fixture, 1)

if "def test_resolve_path_rejects_absolute_path_outside_workspace" not in text:
    raise RuntimeError("Previously added path-boundary tests are missing.")

if "def test_resolve_path_rejects_parent_directory_traversal" not in text:
    raise RuntimeError("Traversal regression test is missing.")

if "def test_resolve_path_rejects_symlink_to_outside_workspace" not in text:
    raise RuntimeError("Symlink regression test is missing.")

output = text.replace("\n", nl).encode("utf-8")
if bom:
    output = b"\xef\xbb\xbf" + output

path.write_bytes(output)
print("FIXTURE=ADDED")
print("TEST_SHA256=" + hashlib.sha256(output).hexdigest())