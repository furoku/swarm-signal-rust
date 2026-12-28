"""Local POSIX supervisor of explicit, trusted subprocess argv. No sandbox."""
import math
import os
import select
import subprocess
import threading
import time

try:
    from .competition_run import CompetitionRun
except ImportError:
    from competition_run import CompetitionRun


def _duration(value, label, *, allow_zero=False):
    if type(value) not in (int,float) or not math.isfinite(value) or value<0 or (not allow_zero and value==0):
        raise ValueError(f"invalid {label}")
    return value


class _Drain:
    """Bounded prefix capture; continuously discard excess bytes."""
    def __init__(self, pipe, cap):
        self.pipe=pipe
        self.cap=cap
        self.buf=bytearray()
        self.truncated=False
        self.lock=threading.Lock()
        self.done=threading.Event()
        self.exited=threading.Event()
        self.thread=threading.Thread(target=self._read,daemon=True)
        self.thread.start()

    def _read(self):
        try:
            fd=self.pipe.fileno()
            os.set_blocking(fd,False)
            while True:
                ready,_,_=select.select([fd],[],[],.025)
                if not ready:
                    if self.exited.is_set():
                        break
                    continue
                try:
                    chunk=os.read(fd,8192)
                except BlockingIOError:
                    continue
                if not chunk:
                    break
                with self.lock:
                    room=self.cap-len(self.buf)
                    self.buf.extend(chunk[:room])
                    if len(chunk)>room:
                        self.truncated=True
                # Don't let an inherited pipe held by a descendant prevent
                # reconciliation indefinitely after the owned child exits.
                if self.exited.is_set():
                    # Drain a bounded final burst; direct child already exited.
                    self.truncated=True
                    break
        finally:
            self.pipe.close()
            self.done.set()

    def read(self):
        with self.lock:
            # 'replace' may expand invalid UTF-8 to three bytes. Bound the
            # result's UTF-8 length as well as the original byte buffer.
            value=bytes(self.buf).decode('utf-8','replace')
            encoded=value.encode('utf-8')
            truncated=self.truncated or len(encoded)>self.cap
            return encoded[:self.cap].decode('utf-8','ignore'),truncated


class ProcessSupervisor:
    """One supervisor owns one set of Popen handles; caller owns CompetitionRun."""
    def __init__(self,run,max_parallel=4,max_output_bytes=65536,stop_grace_seconds=.2):
        if not isinstance(run,CompetitionRun):
            raise ValueError("run must be CompetitionRun")
        if type(max_parallel) is not int or not 1<=max_parallel<=1000:
            raise ValueError("invalid max_parallel")
        if type(max_output_bytes) is not int or not 1<=max_output_bytes<=16*1024*1024:
            raise ValueError("invalid max_output_bytes")
        _duration(stop_grace_seconds,"stop_grace_seconds",allow_zero=True)
        if os.name!='posix':
            raise ValueError("this supervisor requires POSIX pipes")
        self.run=run
        self.max_parallel=max_parallel
        self.max_output_bytes=max_output_bytes
        self.grace=stop_grace_seconds
        self.jobs={}
        self.closed=False

    def _check(self):
        if self.closed:
            raise RuntimeError("supervisor closed")

    def spawn(self,lane,argv,*,sequence=1,cwd=None,timeout=None):
        self._check()
        if type(argv) is not list or not argv or any(type(x) is not str or '\0' in x for x in argv) or not argv[0]:
            raise ValueError("argv must be a nonempty explicit list of strings")
        if timeout is not None:
            _duration(timeout,"timeout")
        if type(sequence) is not int or sequence<1:
            raise ValueError("invalid sequence")
        if cwd is not None:
            cwd=os.fspath(cwd)
            if '\0' in os.fsdecode(cwd):
                raise ValueError("invalid cwd")
        self.run._lane(lane)
        if lane in self.jobs:
            raise ValueError("duplicate owned lane")
        if sum(j['state']=='running' for j in self.jobs.values())>=self.max_parallel:
            raise ValueError("parallel capacity exhausted")
        if not self.run.dispatch(lane,sequence):
            raise ValueError("lane already dispatched")
        started=time.monotonic()
        try:
            p=subprocess.Popen(argv,cwd=cwd,stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                               shell=False)
        except (OSError,ValueError) as exc:
            self.jobs[lane]={'process':None,'pid':0,'state':'failed','returncode':None,
                             'stdout':None,'stderr':None,'reason':None,'recorded':False,
                             'exec_error':str(exc)[:1000]}
            self._record(lane,self.jobs[lane])
            raise
        self.jobs[lane]={'process':p,'pid':p.pid,'state':'running','returncode':None,
                         'stdout':_Drain(p.stdout,self.max_output_bytes),
                         'stderr':_Drain(p.stderr,self.max_output_bytes),
                         'started':started,'timeout':timeout,'reason':None,
                         'requested':None,'killed':False,'recorded':False,
                         'exit_observed':None}
        return p.pid

    def _request(self,j,reason,now):
        if j['state']!='running' or j['reason'] is not None:
            return False
        p=j['process']
        if p.poll() is not None:
            return False
        j['reason']=reason
        j['requested']=now
        try:
            p.terminate()
        except ProcessLookupError:
            pass
        return True

    def stop(self,lane):
        self._check()
        if lane not in self.jobs:
            raise KeyError(lane)
        return self._request(self.jobs[lane],'manual',time.monotonic())

    def stop_all(self):
        self._check()
        now=time.monotonic()
        for j in self.jobs.values():
            self._request(j,'manual',now)

    def _record(self,lane,j):
        if j['recorded']:
            return
        # External submit may have consumed the next sequence. Re-read the
        # current highest sequence, and retry a competing external append.
        for attempt in range(4):
            status=self.run.status()
            if status['workers'].get(lane)!='running':
                j['recorded']=True
                return
            seq=status['highest_sequence'].get(lane,0)+1
            outcome='finished' if j['state']=='finished' else 'failed'
            if j['state']=='stopped' and status['stop_requested']:
                outcome='stop_ack'
            proof=j.get('exec_error') or f"observed process exit: {j['returncode']}; state={j['state']}"
            try:
                self.run.finish(lane,seq,outcome,proof)
            except ValueError:
                if attempt==3:
                    raise
                continue
            j['recorded']=True
            return

    def poll(self):
        self._check()
        now=time.monotonic()
        global_stop=self.run.status()['stop_requested']
        for lane,j in self.jobs.items():
            if j['state']!='running':
                self._record(lane,j)
                continue
            p=j['process']
            rc=p.poll()
            if rc is None:
                if global_stop:
                    self._request(j,'global',now)
                elif j['timeout'] is not None and now-j['started']>=j['timeout']:
                    self._request(j,'timeout',now)
                if j['requested'] is not None and not j['killed'] and now-j['requested']>=self.grace:
                    j['killed']=True
                    try:
                        p.kill()
                    except ProcessLookupError:
                        pass
                rc=p.poll()
            if rc is None:
                continue
            # Reap is observed; let readers reach EOF without blocking poll.
            if j['exit_observed'] is None:
                j['exit_observed']=now
            if not (j['stdout'].done.is_set() and j['stderr'].done.is_set()):
                if now-j['exit_observed']>.10:
                    j['stdout'].exited.set()
                    j['stderr'].exited.set()
                continue
            j['returncode']=rc
            j['state']=('timed_out' if j['reason']=='timeout' else
                        'stopped' if j['reason'] is not None else
                        'finished' if rc==0 else 'failed')
            self._record(lane,j)
        return self.snapshot()

    def snapshot(self):
        return {lane:self._snapshot(j) for lane,j in self.jobs.items()}

    @staticmethod
    def _snapshot(j):
        result={k:j[k] for k in ('state','pid','returncode')}
        for stream in ('stdout','stderr'):
            txt,truncated=j[stream].read() if j[stream] is not None else ('',False)
            result[stream]=txt
            result[stream+'_truncated']=truncated
        return result

    def run_until_idle(self,timeout=5):
        self._check()
        _duration(timeout,"timeout",allow_zero=True)
        deadline=time.monotonic()+timeout
        while True:
            self.poll()
            if all(j['state']!='running' for j in self.jobs.values()):
                return True
            remaining=deadline-time.monotonic()
            if remaining<=0:
                return False
            time.sleep(min(.01,remaining))

    def close(self):
        if self.closed:
            return
        self.stop_all()
        try:
            while not self.run_until_idle(max(1,self.grace+1)):
                pass
        finally:
            # If recording fails, ensure handles are still reaped.
            for j in self.jobs.values():
                p=j['process']
                if p is not None:
                    if p.poll() is None:
                        p.kill()
                    p.wait()
                    j['stdout'].exited.set()
                    j['stderr'].exited.set()
                    j['stdout'].thread.join()
                    j['stderr'].thread.join()
            self.closed=True

    def __enter__(self):
        self._check()
        return self

    def __exit__(self,*args):
        self.close()
