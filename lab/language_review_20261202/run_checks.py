"""Run portable mechanics suites. Diagnostics intentionally retain known gaps."""
import pathlib,subprocess,sys,json
HERE=pathlib.Path(__file__).resolve().parent
jobs=[('sphere',HERE/'sphere_assoc',['test_sphere.py']),
      ('association',HERE/'sphere_assoc',['test_assoc.py']),
      ('mirror',HERE/'modules/mirror_exchange_20261129',['-m','unittest','test_mirror']),
      ('adapter',HERE/'modules/ring_adaptation_20261130',['-m','unittest','test_controller','test_levis_adapter']),
      ('process',HERE/'modules/levis_discussion_20261130',['-m','unittest','test_compact_loop','test_failure_memory'])]
rows=[]
for name,cwd,args in jobs:
    r=subprocess.run([sys.executable,'-B',*args],cwd=cwd,text=True,capture_output=True,timeout=180)
    row={'suite':name,'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr};rows.append(row)
    print(name,r.returncode,flush=True)
pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'CHECK_RESULTS.json').write_text(json.dumps(rows,indent=2),encoding='utf-8')
raise SystemExit(any(r['exit_code'] for r in rows))
