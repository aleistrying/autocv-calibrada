"""scripts/check_rules.py: each rule fires on a tiny fake repo, and report mode on the real repo never fails."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_rules", ROOT / "scripts" / "check_rules.py")
cr = importlib.util.module_from_spec(spec)
sys.modules["check_rules"] = cr  # dataclasses resolve the module by name
spec.loader.exec_module(cr)


def write(root: Path, rel: str, src: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(src)


def test_each_rule_fires_on_a_fake_repo(tmp_path):
    write(tmp_path, "prompts/cv_extract.v1.md", "---\nversion: 1\n---\n")
    write(tmp_path, "backend/app/config.py", '"""Settings."""\nimport os\nX = os.getenv("X")\n')
    write(tmp_path, "ai/thing.py", '"""Thing."""\nimport os\nimport openai\nM = "gpt-4o-mini"\nY = os.environ["Y"]\n')
    write(tmp_path, "ai/nodoc.py", "x = 1\n")
    write(tmp_path, "ai/__init__.py", "")
    write(tmp_path, "ai/p.py", '"""P."""\nfrom ai.llm import complete_json\ncomplete_json("nope", {})\n'
                               'complete_json("cv_extract", {})\n')
    write(tmp_path, "backend/app/routers/r.py",
          '"""R."""\n@router.post("/x")\nasync def r():\n    intake()\n    await run_in_threadpool(intake)\n')
    found = {(v.rule, v.path) for v in cr.run(tmp_path)}
    assert found == {
        ("env", "ai/thing.py"), ("llm-client", "ai/thing.py"), ("model-id", "ai/thing.py"),
        ("module-docstring", "ai/nodoc.py"), ("prompt-missing", "ai/p.py"),
        ("async-blocking", "backend/app/routers/r.py"),
    }


def test_report_mode_on_the_repo_exits_zero(capsys):
    assert cr.main([]) == 0
    assert "violation(s)" in capsys.readouterr().out


def test_allowlist_rows_point_at_real_files_with_reasons():
    for (rule, path), why in cr.ALLOWLIST.items():
        assert (ROOT / path).exists(), path
        assert why.strip(), (rule, path)
