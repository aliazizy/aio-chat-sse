"""Real HTTP smoke checks: incremental SSE, Stop, disconnect and restart persistence."""
import json
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
import httpx


def main():
    with tempfile.TemporaryDirectory(prefix='aio-sse-transport-') as directory:
        database = str(Path(directory) / 'transport.sqlite')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        base = f'http://127.0.0.1:{port}'
        command = [sys.executable, '-c',
            "import sys,uvicorn;from app import create_app;uvicorn.run(create_app(sys.argv[1],delay=.012),host='127.0.0.1',port=int(sys.argv[2]),log_level='error')",
            database, str(port)]

        def start():
            process = subprocess.Popen(command, cwd=Path(__file__).parent, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                for _ in range(100):
                    if process.poll() is not None:
                        raise AssertionError('Demo server exited before readiness')
                    try:
                        with httpx.Client(base_url=base, timeout=1) as probe:
                            if probe.get('/api/session').status_code == 200:
                                return process
                    except httpx.TransportError:
                        pass
                    time.sleep(.1)
                raise AssertionError('Demo server did not become ready')
            except BaseException:
                process.terminate(); process.wait(timeout=10)
                raise

        def stop(process):
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait()

        process = start()
        try:
            with httpx.Client(base_url=base, timeout=10) as client:
                csrf = client.get('/api/session').json()['csrf']
                client.headers.update({'Origin': 'http://127.0.0.1:8375', 'X-Demo-CSRF': csrf})
                cid = client.post('/api/conversations').json()['id']

                def run(scenario='normal', action=None):
                    received=[]; at=[]; count=0; kind=''
                    with client.stream('POST', f'/api/conversations/{cid}/stream',json={'content':'Synthetic transport check','scenario':scenario}) as response:
                        assert response.status_code==200
                        assert response.headers['content-type'].startswith('text/event-stream')
                        for line in response.iter_lines():
                            if line.startswith('event: '): kind=line[7:]
                            elif line.startswith('data: '):
                                data=json.loads(line[6:]); received.append((kind,data))
                                if kind=='delta':
                                    count+=1;at.append(time.monotonic())
                                    if count==5 and action=='stop':
                                        assert client.post(f'/api/conversations/{cid}/stop').status_code==200
                                    if count==5 and action=='disconnect': break
                    return received,at

                completed,times=run()
                assert completed[-1]==('done',{'id':completed[0][1]['id'],'status':'completed'})
                assert len(times)>10 and times[-1]-times[0]>.1, 'Transport appears buffered'
                full=client.get(f'/api/conversations/{cid}').json()['turns'][-1]['answer']
                assert full==''.join(data['text'] for name,data in completed if name=='delta')

                stopped,_=run(action='stop')
                assert stopped[-1][0]=='done' and stopped[-1][1]['status']=='stopped'
                partial=client.get(f'/api/conversations/{cid}').json()['turns'][-1]
                assert partial['status']=='stopped' and 0<len(partial['answer'])<len(full)

                failed,_=run(scenario='failure')
                assert failed[-1][0]=='error' and not any(name=='done' for name,_ in failed)
                assert client.get(f'/api/conversations/{cid}').json()['turns'][-1]['status']=='failed'

                run(action='disconnect')
                for _ in range(30):
                    disconnected=client.get(f'/api/conversations/{cid}').json()['turns'][-1]
                    if disconnected['status']!='running': break
                    time.sleep(.05)
                assert disconnected['status']=='stopped' and disconnected['answer']
                saved=client.get(f'/api/conversations/{cid}').json()['turns']
                stop(process); process=None
                process=start()
                restored=client.get(f'/api/conversations/{cid}').json()['turns']
                assert restored==saved
                print(json.dumps({'transport_checks':5,'passed':5,'cases':['incremental_complete','stop_partial','failure_partial','disconnect_partial','restart_persistence'],'live_model_calls':0}))
        finally:
            if process is not None: stop(process)


if __name__=='__main__': main()
