"""Adapt deterministic repair output to LEVIS's R1 gate. Models never receive private cases."""
import ast
import json
from pathlib import Path
import re
import sys
import textwrap

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'code_core_r1'))
from lab.code_core import gate as G
from lab.code_core.contract import Hole


def cases_for(name, cases):
    out=[]
    for item in cases:
        case={'call':name+'('+', '.join(repr(v) for v in item['input'].values())+')'}
        exp=item['expected']
        if 'error' in exp:case['raises']=exp['error']
        else:case['expect']=repr(exp['value'])
        out.append(case)
    return out


def make_hole(name, buggy, public, brief):
    fn=ast.parse(buggy).body[0]
    if not isinstance(fn,ast.FunctionDef) or fn.name!=name:raise ValueError('WRONG_TARGET')
    return Hole({'name':name,'signature':f'def {name}({ast.unparse(fn.args)}):','doc':brief,
                 'examples':cases_for(name,public),'held':[],'deps':[],'imports':[],'pure':True,'max_lines':80},{name})


def choice(text, count):
    if not isinstance(text,str) or not re.fullmatch(r'[1-9][0-9]*',text.strip()):
        raise ValueError('ONE_INTEGER_REQUIRED')
    selected=int(text.strip())
    if not 1<=selected<=count:raise ValueError('CHOICE_OUT_OF_RANGE')
    return selected-1


def chooser_prompt(task_text, candidates):
    if not 2<=len(candidates)<=5:raise ValueError('TWO_TO_FIVE_CANDIDATES_REQUIRED')
    return task_text+'\nSelect the correct repair from these numbered candidates. Reply with ONE integer only.\n'+ '\n'.join(
        f'Candidate {i}:\n```python\n{c["source"]}\n```' for i,c in enumerate(candidates,1))


def body_prompt(hole, buggy=None):
    return ('Complete ONLY the indented function body. No def line, imports, explanation or fences.\n'+
            ('Broken code to repair:\n```python\n'+buggy+'\n```\n' if buggy else '')+
            hole.signature+'\n    # '+hole.doc.replace('\n',' ')+'\n'+
            '\n'.join('# '+c['call']+' -> '+c.get('expect','raises '+c.get('raises','')) for c in hole.examples))


def wrap_body(text, hole):
    if not isinstance(text,str) or len(text)>6000:raise ValueError('BODY_SIZE_LIMIT')
    raw=text.strip('\n')
    if raw.lstrip().startswith('```'):
        lines=raw.strip().splitlines()
        if lines[-1].strip()!='```':raise ValueError('UNCLOSED_BODY_FENCE')
        raw='\n'.join(lines[1:-1])
    body=textwrap.dedent(raw).strip('\n')
    if not body.strip():raise ValueError('EMPTY_BODY')
    tree=ast.parse(body)
    if any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) for n in ast.walk(tree)):
        raise ValueError('BODY_ONLY_REQUIRED')
    source=hole.signature+'\n'+textwrap.indent(body,'    ')+'\n'
    refusal=G.check_static(source,hole)
    if refusal:raise ValueError('STATIC_REFUSAL:'+refusal['code'])
    return source


def public_gate(source,hole):
    v,src=G.gate('```python\n'+source+'\n```',hole,[],timeout=5,memory_mb=256)
    return dict(v),src


def private_grade(source,hole,cases):
    # Expected answers stay in the parent; the restricted child receives calls only.
    refusal=G.check_static(source,hole)
    if refusal:return {'passed':0,'total':len(cases),'pass':False,'first_failing_category':'STATIC_REFUSAL'}
    result=G.run_cases([source],cases_for(hole.name,cases),True,timeout=5,memory_mb=256)
    rows=result.get('results',[])
    passed=sum(bool(x.get('ok')) for x in rows)
    first=next((('MUTATION' if r.get('mutated') else 'EXCEPTION' if r.get('raised') else 'VALUE') for r in rows if not r.get('ok')),None)
    return {'passed':passed,'total':len(cases),'pass':len(rows)==len(cases) and passed==len(cases),
            'first_failing_category':result.get('error') or ('LOAD_ERROR' if result.get('load_error') else first),
            'memory_limit':result.get('memory_limit')}
