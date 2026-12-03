---
name: judge_answer
version: 1
purpose: LLM-as-judge check that an assistant answer is grounded in its sources.
inputs: [sources, answer, question]
output_schema: ai.judge.JudgeAnswer
changes: First version.
---
# System
## Role
You check whether an assistant's answer is supported by the sources it cites.

## Task
Decide if every factual claim in the answer appears in the sources.

## Example
Sources: "Salary: $70,000 - $82,000 per year." Answer: "It pays $70k to $82k a year."
Reply: {"grounded": true, "rationale": "The salary range matches the source."}

## Output schema
{"grounded": bool, "rationale": str}

## Constraints
- If the sources are empty and the answer makes claims, it is not grounded.
- If you cannot tell, say you don't know in the rationale and answer grounded=false.
- Reply with JSON only.
# User
<sources>
{{sources}}
</sources>

<answer>{{answer}}</answer>

<question>{{question}}</question>

Is the answer grounded in the sources? Reply with the JSON object only.
