"""agent_system v4: a "Citations" section, every posting named in the answer must be in source_ids."""

from ai.prompts import load as load_prompt


def test_v4_is_the_default_and_has_the_citations_section():
    prompt = load_prompt("agent_system")
    assert prompt.version == "4"
    assert "## Citations" in prompt.system
    assert "source_ids lists the id of every posting your answer names or uses" in prompt.system
    assert "Do not guess about what the tool results do not show" in prompt.system


def test_v4_keeps_the_v3_rules():
    system = load_prompt("agent_system", 4).system
    assert '<tool_result tool="NAME">' in system and "Never call a 5th tool" in system


def test_v3_text_is_untouched():
    assert "## Citations" not in load_prompt("agent_system", 3).system
