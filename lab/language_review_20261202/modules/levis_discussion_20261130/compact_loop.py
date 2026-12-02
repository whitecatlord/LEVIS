"""Small code-first proposal loop. No weight updates, file edits, private feedback or model-authored tests."""
import ast
import difflib
import hashlib
from pathlib import Path
import sys

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'ring_adaptation_20261130'))
import controller as C

SYSTEM='Return only the function body. LEVIS owns the signature, files and checks. No explanations, imports or test edits.'


def prompt(hole,buggy,feedback=None):
    value=C.body_prompt(hole,buggy)
    if feedback:
        value+='\nRejected body:\n'+feedback['raw'][:1800]+'\nOne public refusal: '+feedback['message'][:700]+'\nReturn the corrected body only.'
    if len(value)>6000:raise ValueError('COMPACT_PROMPT_BUDGET_EXCEEDED')
    return value


def propose(hole,buggy,worker,max_attempts=3):
    if not 1<=max_attempts<=3:raise ValueError('BOUNDED_ATTEMPTS_REQUIRED')
    trail=[];seen=set();feedback=None
    for attempt in range(1,max_attempts+1):
        user=prompt(hole,buggy,feedback)
        text,meta=worker.complete(SYSTEM,user,{'temperature':0,'seed':7,'num_predict':192,'repeat_penalty':1.0})
        source=None;verdict=None
        try:
            if meta.get('truncated'):raise ValueError('REPLY_TRUNCATED')
            source=C.wrap_body(text,hole)
            identity=ast.dump(ast.parse(source),include_attributes=False)
            if identity in seen:raise ValueError('DUPLICATE_REJECTED_BODY')
            seen.add(identity)
            verdict,source=C.public_gate(source,hole)
            message=verdict['message']
        except (ValueError,SyntaxError) as e:message=type(e).__name__+':'+str(e)
        step={'attempt':attempt,'reply_sha256':hashlib.sha256(text.encode()).hexdigest(),
              'prompt_characters':len(user),'public_verdict':verdict,'message':message}
        trail.append(step)
        if verdict and verdict['ok']:
            return {'status':'PROPOSED','source':source,'attempts':attempt,'trail':trail,
                    'private_validation':'NOT_EVALUATED','authority_effect':'NONE'}
        # Preserve even malformed code; only public feedback is available to this controller.
        feedback={'raw':text,'message':message}
    return {'status':'UNRESOLVED','source':None,'attempts':len(trail),'trail':trail,
            'private_validation':'NOT_EVALUATED','authority_effect':'NONE'}


def proposal_diff(original,name,proposed,expected_sha256):
    """Controller targets one top-level function in exact source bytes. Returns preview only."""
    if hashlib.sha256(original.encode('utf-8')).hexdigest()!=expected_sha256:
        raise ValueError('SOURCE_CHANGED_SINCE_TARGETING')
    tree=ast.parse(original)
    matches=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name]
    new=ast.parse(proposed)
    if len(matches)!=1 or len(new.body)!=1 or not isinstance(new.body[0],ast.FunctionDef) or new.body[0].name!=name:
        raise ValueError('ONE_EXACT_TARGET_REQUIRED')
    old=matches[0];replacement=new.body[0]
    if old.decorator_list or replacement.decorator_list or ast.dump(old.args)!=ast.dump(replacement.args):
        raise ValueError('SIGNATURE_OR_DECORATOR_CHANGED')
    lines=original.splitlines(keepends=True)
    updated=''.join(lines[:old.lineno-1])+proposed.rstrip()+'\n'+''.join(lines[old.end_lineno:])
    compile(updated,'<proposal-preview>','exec')  # Parse/compile only; no execution.
    return {'source':updated,'diff':''.join(difflib.unified_diff(original.splitlines(True),updated.splitlines(True),
            fromfile='current',tofile='proposal')),'authority_effect':'NONE'}
