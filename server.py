"""BubbleForge v0.38.0 Return 5 simulator and array archive.

Return 5 uses solved waveforms. Array sessions start only on explicit
requests from the archive. Binds localhost only.
"""
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from pathlib import Path
import json,threading,traceback,urllib.parse,time


ROOT=Path(__file__).resolve().parent
# Expose the individual project maps and the chamber study, keeping local
# KiCad projects outside the static document routes.
STUDY_FILES = {
    f'/hardware/{project}/{name}': ROOT / 'hardware' / project / name
    for project, files in [('expansion96', ('connections.csv', 'tiles.csv', 'BOM.csv', 'power.json', 'harness.csv', 'schedule.csv')),
                           ('return5', ('connections.csv', 'BOM.csv')),
                           ('return5b', ('connections.csv', 'BOM.csv'))]
    for name in files
}
STUDY_FILES['/research/expansion_targets.json'] = ROOT / 'research' / 'expansion_targets.json'
STUDY_FILES['/research/return5_sequence.json'] = ROOT / 'research' / 'return5_sequence.json'
SESSIONS={}
GUARD=threading.Lock()
SEARCH=threading.Lock()
class Handler(SimpleHTTPRequestHandler):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,directory=str(ROOT),**kwargs)
    def translate_path(self,path):
        page = urllib.parse.urlsplit(path).path.rstrip('/')
        if page in ('', '/return5', '/assets/return5.html'):
            return str(ROOT / 'index.html')
        if page in ('/wiring', '/array'):
            return str(ROOT / 'assets' / (page[1:] + '.html'))
        return super().translate_path(path)
    def send_head(self):
        # Build tools can put links to external SDKs and filesystems in the
        # checkout. Only serve the web UI and its design artifacts.
        target = Path(self.translate_path(self.path)).resolve()
        route = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
        if route.startswith(('/hardware/expansion96/', '/hardware/return5/', '/hardware/return5b/', '/research/')):
            allowed = STUDY_FILES.get(route) == target
        else:
            allowed = (target in (ROOT, ROOT / 'index.html') or
                       target.parent in (ROOT / 'assets', ROOT / 'hardware', ROOT / 'docs'))
        if not allowed or (target != ROOT and not target.is_file()):
            self.send_error(404)
            return None
        return super().send_head()
    def send_json(self,data,status=200):
        encoded=json.dumps(data,allow_nan=False,separators=(',',':')).encode('utf-8')
        self.send_response(status)
        for k,v in {'Content-Type':'application/json; charset=utf-8',
                    'Content-Length':str(len(encoded)),'Cache-Control':'no-store',
                    'X-Content-Type-Options':'nosniff'}.items():self.send_header(k,v)
        self.end_headers();self.wfile.write(encoded)
    def do_POST(self):
        path=urllib.parse.urlsplit(self.path).path
        if not (ROOT/'assets/array.html').is_file() or path not in (
            '/api/live/init', '/api/live/tick', '/api/live/optimize', '/api/live/run', '/api/live/profiles'
        ):
            return self.send_json({'error':'Unsupported simulation endpoint'},404)
        try:
            # The Return 5 dashboard runs entirely from the static waveforms.
            # Only archived array requests need the numerical Python stack.
            from live_runtime import LiveSession
            from expando import (DEFAULT_BUS_W, STUDY_RATES_HZ, at_bus_load, design_expando_operating_point, high_return_point,
                                 low_loss_point, optimize_expando)
            length=int(self.headers.get('Content-Length',0))
            if not 1<=length<=4096:raise ValueError('JSON body required, maximum 4 KiB')
            req=json.loads(self.rfile.read(length))
            if not isinstance(req,dict):raise ValueError('JSON request must be an object')
            if path=='/api/live/init':
                rate = req.get('rate_hz', STUDY_RATES_HZ[0])
                if set(req)-{'rate_hz','baseline','load_w'} or type(rate) is not int or rate not in STUDY_RATES_HZ:
                    raise ValueError('Expected 8 or 256 Hz per cell')
                if type(req.get('baseline',False)) is not bool:
                    raise ValueError('Expected a boolean baseline flag')
                op = design_expando_operating_point(rate) if req.get('baseline') else low_loss_point(rate)
                session=LiveSession(operating=at_bus_load(op, req.get('load_w', DEFAULT_BUS_W)))
                with GUARD:
                    # Retain active sessions; retire only those without requests for 24h.
                    if len(SESSIONS)>150:
                        cutoff=time.monotonic()-86400
                        for key,s in list(SESSIONS.items()):
                            if s._last<cutoff:del SESSIONS[key]
                    SESSIONS[session.id]=session
                return self.send_json(session.advance(include_field=True))
            allowed={'session','speed'} if path=='/api/live/tick' else ({'session','running'} if path=='/api/live/run' else {'session'})
            if path == '/api/live/optimize':
                allowed.add('objective')
            if set(req)-allowed:raise ValueError('Unsupported request controls')
            session_id=req.get('session')
            if not isinstance(session_id,str):raise ValueError('Session id required')
            with GUARD:session=SESSIONS.get(session_id)
            if session is None:raise ValueError('Unknown session: refresh the simulator')
            if path=='/api/live/tick':
                return self.send_json(session.advance(speed=req.get('speed')))
            if path=='/api/live/run':
                return self.send_json(session.set_running(req.get('running')))
            if path=='/api/live/profiles':
                return self.send_json(session.export_profiles())
            objective = req.get('objective', 'return')
            if objective not in ('loss', 'return'):
                raise ValueError('Expected loss or return')
            # Interactive buttons use the verified winners. The original API
            # without a selected objective still runs a full fixed-energy sweep.
            with SEARCH:
                rate = session.operating['bubble_array']['repetition_hz_per_cell']
                if 'objective' in req:
                    candidate = low_loss_point(rate) if objective == 'loss' else high_return_point(rate)
                    search = dict(found=True, useful_recovery_W=LiveSession._useful_recovery_rate(candidate))
                else:
                    search = dict(optimize_expando(rate))
                    candidate = dict(search.pop('operating'), profile_mode='high_return')
            load = int(session.operating['converter_output_W'])
            candidate = at_bus_load(candidate, load)
            if load != 72 and 'objective' not in req:
                # Absolute watts at the selected load replace the 72 W sweep percentages.
                search = dict(found=True, useful_recovery_W=LiveSession._useful_recovery_rate(candidate),
                              tested=search['tested'], bus_W=load)
            applied,snapshot=session.apply_if_better(candidate, objective=objective)
            search.update(applied=applied,objective=objective)
            return self.send_json({'optimization':search,'simulation':snapshot})
        except (ValueError,TypeError,OverflowError,ArithmeticError,KeyError) as exc:
            return self.send_json({'error':str(exc)},400)
        except Exception:
            traceback.print_exc();return self.send_json({'error':'Unexpected physics calculation error'},500)

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--port',type=int,default=8765)
    port=parser.parse_args().port
    print(f'BubbleForge v0.38.0 | http://127.0.0.1:{port}',flush=True)
    ThreadingHTTPServer(('127.0.0.1',port),Handler).serve_forever()
