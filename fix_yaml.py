import re

with open("/Users/amaster/Q250-V3-Opti/.github/workflows/aws-quality-gates.yml", "r") as f:
    content = f.read()

# Find and replace the problematic python3 -c block
old_block = '''        python3 -c "
import json
with open('gate_results.json') as f:
    data = json.load(f)

checks = data.get('int8_comparison', {})
for name, check in checks.items():
    status = check.get('status', 'UNKNOWN')
    mode = check.get('validation_mode', 'UNKNOWN')
    evidence = check.get('evidence', check.get('reason', 'No evidence'))
    print(f'  {name}: {status} ({mode}) - {evidence}')
        "'''

new_block = '''        python3 -c "
import json
with open('gate_results.json') as f:
    data = json.load(f)

checks = data.get('int8_comparison', {})
for name, check in checks.items():
    status = check.get('status', 'UNKNOWN')
    mode = check.get('validation_mode', 'UNKNOWN')
    evidence = check.get('evidence', check.get('reason', 'No evidence'))
    print(f'  {name}: {status} ({mode}) - {evidence}')
"'''

if old_block in content:
    content = content.replace(old_block, new_block)
    with open("/Users/amaster/Q250-V3-Opti/.github/workflows/aws-quality-gates.yml", "w") as f:
        f.write(content)
    print("Fixed!")
else:
    print("Pattern not found - trying alternative...")
    # Try with different indentation
    import re

    content2 = re.sub(
        r'python3 -c "\nimport json\nwith open\(\'gate_results\.json\'\) as f:.*?        "',
        "python3 -c \"\nimport json\nwith open('gate_results.json') as f:\n    data = json.load(f)\n\nchecks = data.get('int8_comparison', {})\nfor name, check in checks.items():\n    status = check.get('status', 'UNKNOWN')\n    mode = check.get('validation_mode', 'UNKNOWN')\n    evidence = check.get('evidence', check.get('reason', 'No evidence'))\n    print(f'  {name}: {status} ({mode}) - {evidence}')\n\"",
        content,
        flags=re.DOTALL,
    )
    if content2 != content:
        with open("/Users/amaster/Q250-V3-Opti/.github/workflows/aws-quality-gates.yml", "w") as f:
            f.write(content2)
        print("Fixed with regex!")
    else:
        print("Still not found")
