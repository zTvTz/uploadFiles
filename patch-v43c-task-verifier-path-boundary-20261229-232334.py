import hashlib
import pathlib
import sys

source_path = pathlib.Path(sys.argv[1])
test_path = pathlib.Path(sys.argv[2])

expected_source = "555b1f7a831432a40e3d44a44cc471607d04bb07b6567f2d8414fab4700b1b5e"
expected_test = "6f2f321a01478bd794fb33beac31fc51a3a4ad3d2b11f77d7af00005b2bdbfca"

def sha(data):
    return hashlib.sha256(data).hexdigest()

source_raw = source_path.read_bytes()
test_raw = test_path.read_bytes()

if sha(source_raw) != expected_source:
    raise RuntimeError("Source baseline changed before patcher execution.")
if sha(test_raw) != expected_test:
    raise RuntimeError("Test baseline changed before patcher execution.")

def decode_preserving_newlines(raw):
    bom = raw.startswith(b"\xef\xbb\xbf")
    data = raw[3:] if bom else raw
    text = data.decode("utf-8")
    newline = "\r\n" if b"\r\n" in raw else "\n"
    return text.replace("\r\n", "\n"), newline, bom

source_text, source_nl, source_bom = decode_preserving_newlines(source_raw)
test_text, test_nl, test_bom = decode_preserving_newlines(test_raw)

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
    raise RuntimeError(
        "Expected exactly one _resolve_path method anchor; found "
        + str(source_text.count(old_method))
    )

test_import_anchor = "import pytest\n"
if test_text.count(test_import_anchor) != 1:
    raise RuntimeError("Expected exactly one pytest import anchor.")

if "import rigby2d_agent.task_verifier as task_verifier_module" in test_text:
    raise RuntimeError("Test module alias already exists.")

test_additions = '''

import rigby2d_agent.task_verifier as task_verifier_module


def test_resolve_path_rejects_absolute_path_outside_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(task_verifier_module, "WORKSPACE", tmp_path)

    outside = tmp_path.parent / "outside-project.rig"
    with pytest.raises(ValueError, match="inside the configured workspace"):
        TaskVerifier._resolve_path(str(outside))


def test_resolve_path_rejects_parent_directory_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(task_verifier_module, "WORKSPACE", tmp_path)

    traversal = tmp_path / ".." / "outside-project.rig"
    with pytest.raises(ValueError, match="inside the configured workspace"):
        TaskVerifier._resolve_path(str(traversal))


def test_resolve_path_rejects_symlink_to_outside_workspace(tmp_path, monkeypatch):
    monkeypatch.setattr(task_verifier_module, "WORKSPACE", tmp_path)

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

source_text = source_text.replace(old_method, new_method, 1)
test_text = test_text.replace(
    test_import_anchor,
    test_import_anchor + "import rigby2d_agent.task_verifier as task_verifier_module\n",
    1
)

# Remove the duplicate alias from the appended block; it was inserted with the import above.
test_additions = test_additions.replace(
    "\nimport rigby2d_agent.task_verifier as task_verifier_module\n",
    "\n",
    1
)

if not test_text.endswith("\n"):
    test_text += "\n"

test_text += test_additions

source_output = source_text.replace("\n", source_nl)
test_output = test_text.replace("\n", test_nl)

if source_bom:
    source_bytes = b"\xef\xbb\xbf" + source_output.encode("utf-8")
else:
    source_bytes = source_output.encode("utf-8")

if test_bom:
    test_bytes = b"\xef\xbb\xbf" + test_output.encode("utf-8")
else:
    test_bytes = test_output.encode("utf-8")

source_path.write_bytes(source_bytes)
test_path.write_bytes(test_bytes)

print("PATCH=APPLIED")
print("SOURCE_SHA256=" + sha(source_bytes))
print("TEST_SHA256=" + sha(test_bytes))