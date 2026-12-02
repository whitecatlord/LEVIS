"""The prompt a slow model sees: one function, its neighbours' signatures, examples, and at most one failure.

Kept deliberately small (a few hundred tokens). The stable part (SYSTEM and the fixed header) comes first, so an
engine that reuses a matching prompt prefix only has to read the part that changed.
"""

SYSTEM = ('You write one Python function at a time for LEVIS. LEVIS tests every function itself and tells you the '
          'exact result. Reply with only the complete function in one ```python block. Do not add imports unless the '
          'task lists them. Do not print, read input, or touch files.')


def dep_block(dep):
    first = dep.examples[0]
    shown = f'{first["call"]} == {first["expect"]}' if 'expect' in first else f'{first["call"]} raises {first["raises"]}'
    return f'{dep.stub_text()}    ...\n    # e.g. {shown}\n'


def example_lines(hole):
    out = []
    for c in hole.examples:
        out.append(f'>>> {c["call"]}')
        out.append(c['expect'] if 'expect' in c else f'raises {c["raises"]}')
    return '\n'.join(out)


def build(hole, deps, feedback=None, style_example=None):
    parts = ['Write this Python function.', '']
    if hole.imports:
        parts += [f'You may import: {", ".join(hole.imports)} (inside the function).', '']
    code = []
    if deps:
        code.append('# Already written and tested. You may call these:')
        code += [dep_block(d) for d in deps]
        code.append('# Write this one:')
    code.append(hole.stub_text().rstrip())
    parts += ['```python', '\n'.join(code), '```', '', 'Examples:', example_lines(hole)]
    if hole.pure:
        parts += ['', 'Do not modify the arguments; build and return new values.']
    if style_example:
        parts += ['', 'A function LEVIS verified earlier, for reference:', '```python', style_example.rstrip(), '```']
    if feedback:
        parts += ['', 'Your previous attempt failed:']
        if feedback.get('code'):
            parts += ['```python', feedback['code'].rstrip(), '```']
        parts += [feedback['message'], 'Fix it and reply with the whole corrected function.']
    return '\n'.join(parts) + '\n'
