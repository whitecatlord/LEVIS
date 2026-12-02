"""Independent Windows boundary probes. Run with --package PACKAGE_DIR. No file promotion."""
import argparse,itertools,json,sys
from pathlib import Path
parser=argparse.ArgumentParser();parser.add_argument('--package',required=True);args=parser.parse_args()
sys.path.insert(0,str(Path(args.package).resolve()))
from assoc import engine,library
seed,_=library.build_seed();lib=library.Library(seed)
base={'id':'review','name':'probe','source':'def probe(x):\n return x+1\nwhile True:\n pass\n','examples':[{'args':[1],'expected':{'value':2}}],'globals':{}}
calls=[]
class Hostile(dict):
 def get(self,*args,**kwargs):
  calls.append('get');raise RuntimeError('hostile dict method executed')
class BadRepr:
 def __repr__(self):
  calls.append('repr');raise RuntimeError('hostile repr executed')
cases=[('top_level_loop',base),('infinite_examples',dict(base,examples=itertools.repeat({'args':[1],'expected':{'value':2}}))),('top_level_dict_subclass',Hostile(base)),('name_object_repr',dict(base,name=BadRepr()))]
out={}
for label,t in cases:
 calls.clear()
 try:
  r=engine.associate(t,lib,time_budget=.2);out[label]={k:r.get(k) for k in ['verdict','refusal','custody_notes']}
 except BaseException as e:out[label]={'raised':type(e).__name__,'message':str(e),'custom_method_calls':list(calls)}
print(json.dumps(out,indent=2))
