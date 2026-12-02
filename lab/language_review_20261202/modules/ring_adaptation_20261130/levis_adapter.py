"""Reusable proposal interface for LEVIS workers: complete(system, user, options).

Consumes a completed ring-1 result. Returns proposals only, never installation authority.
The caller runs ring 1 on trusted task/project copies; private grading is outside this module.
"""
import controller as C


def propose(hole, task_text, ring, worker):
    candidates=ring.get('candidates',[])
    state=ring.get('verdict')
    if state not in ('NONE','SINGLE','AMBIGUOUS'):
        raise ValueError('INVALID_RING1_STATE')
    if (state=='NONE' and candidates) or (state=='SINGLE' and len(candidates)!=1) or (state=='AMBIGUOUS' and len(candidates)<2):
        raise ValueError('RING1_STATE_COUNT_CONFLICT')
    trail=[]
    def result(code,origin):
        verdict,source=C.public_gate(code,hole)
        trail.append({'origin':origin,'public_verdict':verdict})
        if verdict['ok']:
            return {'status':'PROPOSED','source':source,'origin':origin,'trail':trail,
                    'authority_effect':'NONE','private_validation':'NOT_EVALUATED'}
    if state=='SINGLE':
        accepted=result(candidates[0]['source'],{'ring':1,'rank':1,'model_calls':0})
        if accepted:return accepted
    elif state=='AMBIGUOUS':
        text,meta=worker.complete('Select one code candidate. Reply with one number only.',
                                 C.chooser_prompt(task_text,candidates[:5]),
                                 {'temperature':0,'seed':7,'num_predict':8,'repeat_penalty':1.0})
        try:
            if meta.get('truncated'):raise ValueError('TRUNCATED_CHOICE')
            i=C.choice(text,len(candidates[:5]))
            accepted=result(candidates[i]['source'],{'ring':2,'mode':'CHOOSER','rank':candidates[i]['rank'],'model_calls':1})
            if accepted:return accepted
        except (ValueError,SyntaxError) as e:trail.append({'refusal':str(e)})
    else:
        for seed in range(1,11):
            text,meta=worker.complete('Write only a Python function body. No explanation.',C.body_prompt(hole),
                                     {'temperature':0.8,'seed':seed,'num_predict':192,'repeat_penalty':1.0})
            try:
                if meta.get('truncated'):raise ValueError('TRUNCATED_BODY')
                accepted=result(C.wrap_body(text,hole),{'ring':2,'mode':'BODY_ONLY','seed':seed,'model_calls':seed})
                if accepted:return accepted
            except (ValueError,SyntaxError) as e:trail.append({'seed':seed,'refusal':str(e)})
    return {'status':'UNRESOLVED','source':None,'trail':trail,'authority_effect':'NONE','private_validation':'NOT_EVALUATED'}
