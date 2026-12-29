import hashlib
import pathlib
import sys

source = pathlib.Path(sys.argv[1])
test = pathlib.Path(sys.argv[2])

EXPECTED_SOURCE = "555b1f7a831432a40e3d44a44cc471607d04bb07b6567f2d8414fab4700b1b5e"
EXPECTED_TEST = "6f2f321a01478bd794fb33beac31fc51a3a4ad3d2b11f77d7af00005b2bdbfca"

def load(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise RuntimeError("Baseline mismatch: " + str(path))
    bom = raw.startswith(b"\xef\xbb\xbf")
    data = raw[3:] if bom else raw
    text = data.decode("utf-8").replace("\r\n", "\n")
    newline = "\r\n" if b"\r\n" in raw else "\n"
    return text, newline, bom

source_text, source_nl, source_bom = load(source, EXPECTED_SOURCE)
test_text, test_nl, test_bom = load(test, EXPECTED_TEST)

old_method = '''    @staticmethod
    def _resolve_path(project_path: str) -> Path:
        if not isinstance(project_path, str) or not project_path.strip():
            raise ValueError("project_path must be a non-empty string.")

        path = Path(project_path)

        if not path.is_absolute():
            path = Path(WORKSPACE) / path

        return path.resolve()
'''

new_method = '''    @staticmethod
    def _resolve_path(project_path: str) -> Path:
        if not isinstance(project_path, str) or not project_path.strip():
            raise ValueError("project_path must be a non-empty string.")

        workspace = Path(WORKSPACE).resolve()
        path = Path(project_path)

        if not path.is_absolute():
            path = workspace / path

        resolved = path.resolve()

        try:
            resolved.relative_to(workspace)
        except ValueError as exc:
            raise ValueError(
                "project_path must resolve inside the configured workspace."
            ) from exc

        return resolved
'''

if source_text.count(old_method) != 1:
    raise RuntimeError("TaskVerifier resolver anchor is not unique.")

source_text = source_text.replace(old_method, new_method, 1)

if test_text.count("import pytest\n") != 1:
    raise RuntimeError("Expected exactly one pytest import.")

if "task_verifier_module" in test_text:
    raise RuntimeError("Unexpected existing module alias in baseline test.")

fixture = '''import rigby2d_agent.task_verifier as task_verifier_module


@pytest.fixture(autouse=True)
def _use_tmp_path_as_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(
        task_verifier_module,
        "WORKSPACE",
        tmp_path,
    )


'''

test_text = test_text.replace("import pytest\n", "import pytest\n" + fixture, 1)

regressions = '''
def test_resolve_path_rejects_absolute_path_outside_workspace(tmp_path):
    outside = tmp_path.parent / "outside-project.rig"
    with pytest.raises(ValueError, match="inside the configured workspace"):
        TaskVerifier._resolve_path(str(outside))


def test_resolve_path_rejects_parent_directory_traversal(tmp_path):
    traversal = tmp_path / ".." / "outside-project.rig"
    with pytest.raises(ValueError, match="inside the configured workspace"):
        TaskVerifier._resolve_path(str(traversal))


def test_resolve_path_rejects_symlink_to_outside_workspace(tmp_path):
    outside = tmp_path.parent / (tmp_path.name + "-outside")
    outside.mkdir()
    link = tmp_path / "outside-link"

    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError as exc:
        pytest.skip("Directory symlink creation is unavailable: " + str(exc))

    escaped = link / "external-project.rig"
    with pytest.raises(ValueError, match="inside the configured workspace"):
        TaskVerifier._resolve_path(str(escaped))
'''

if "test_resolve_path_rejects_absolute_path_outside_workspace" in test_text:
    raise RuntimeError("Path regression tests already exist.")

# Important: exactly one newline at EOF; do not append a blank line.
test_text = test_text.rstrip() + regressions.rstrip() + "\n"

def write(path, text, newline, bom):
    data = text.replace("\n", newline).encode("utf-8")
    if bom:
        data = b"\xef\xbb\xbf" + data
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()

source_hash = write(source, source_text, source_nl, source_bom)
test_hash = write(test, test_text, test_nl, test_bom)

print("SOURCE_PATCH=APPLIED")
print("SOURCE_SHA256=" + source_hash)
print("TEST_PATCH=APPLIED")
print("TEST_SHA256=" + test_hash)
print("TEST_EOF_SINGLE_NEWLINE=" + str(test.read_bytes().endswith(b"\n") and not test.read_bytes().endswith(b"\n\n")))