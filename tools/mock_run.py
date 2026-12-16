"""Run the offline rehearsal and regression suite. No live account is used."""
import argparse
import json
import os
from pathlib import Path
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import pytest
import coverage
import tempfile

class Report:
    def __init__(self):
        self.results = {}
    def pytest_runtest_logreport(self, report):
        if report.when == 'call' or report.failed:
            self.results[report.nodeid] = report.outcome


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report', default='mock-report.json', help='Report destination')
    args=parser.parse_args()
    report=Report()
    measured=coverage.Coverage(source=['app'], branch=True, data_file=None)
    measured.start()
    code=pytest.main(['-q', 'tests'], plugins=[report])
    measured.stop()
    with tempfile.TemporaryDirectory(prefix='tempo-coverage-') as temp:
        coverage_path=Path(temp)/'coverage.json'
        measured.json_report(outfile=str(coverage_path))
        details=json.loads(coverage_path.read_text())
    if any('functions' not in entry for entry in details['files'].values()):
        raise RuntimeError('Coverage JSON lacks function data; use the pinned coverage version.')
    functions=[info for entry in details['files'].values() for name,info in entry['functions'].items() if name]
    module=next(m for name,m in sys.modules.items() if name.endswith('conftest') and hasattr(m,'ROUTE_VISITS'))
    visits=module.ROUTE_VISITS
    from app.main import create_app
    from app.config import Settings
    expected={method+' '+route.path for route in create_app(Settings()).routes
              if hasattr(route,'methods') for method in route.methods if method!='HEAD'}
    missing=sorted(key for key in expected if not any(200<=status<400 for status in visits.get(key,())))
    output={'generated_at':datetime.now(timezone.utc).isoformat(),
        'mode':'OFFLINE MOCK — temporary databases and fake Spotify responses; network connections blocked',
        'coverage':{'functions_total':len(functions),'functions_exercised':sum(info['summary']['covered_lines']>0 for info in functions),'totals':details['totals'],'files':{name:{'summary':v['summary'],'missing_lines':v['missing_lines'],'missing_branches':v['missing_branches'],'unexecuted_functions':[fn for fn,info in v.get('functions',{}).items() if fn and info['summary']['covered_lines']==0]} for name,v in details['files'].items()}},
        'tests':report.results,'passed':sum(v=='passed' for v in report.results.values()),
        'failed':sum(v=='failed' for v in report.results.values()),
        'routes':{key:sorted(visits.get(key,())) for key in sorted(expected)},
        'routes_without_success_case':missing,
        'limitations':['Mock success does not establish live Spotify account permissions, catalog availability, or export success.',
                       'Coverage measures Python execution, not proof of all possible inputs. Browser appearance requires separate checks.']}
    Path(args.report).resolve().write_text(json.dumps(output,indent=2)+'\n')
    print(f'Offline checks: {output["passed"]} passed; {output["failed"]} failed. Routes exercised successfully: {len(expected)-len(missing)}/{len(expected)}.')
    if missing:print('Missing successful route cases:', ', '.join(missing))
    return int(code) or bool(missing)

if __name__=='__main__':
    raise SystemExit(main())
