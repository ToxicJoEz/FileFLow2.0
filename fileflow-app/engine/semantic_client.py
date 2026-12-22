"""Optional semantic bridge. Main application has no AI-runtime dependencies."""
import atexit
import heapq
import json
import os
from pathlib import Path
import queue
import subprocess
import threading
import time

_process=None
_responses=None
_worker={}                      # The running worker's ready message: backend, device, model.
_config={'device':'auto'}       # Requested settings; a change restarts the worker.
_last_used=0.0
_progress={'stage':'idle','filesDone':0,'filesTotal':0,'passages':0,'device':None,'backend':None}
_lock=threading.RLock()          # One user of the worker at a time (search or background).
REQUEST_BLOCKS=64                # Large requests let the worker sort and batch passages efficiently.
REQUEST_CHARS=64000
SNAPSHOT_SECONDS=1.5

def progress_status():
    return dict(_progress)

def worker_info():
    return dict(_worker)

class Cancelled(Exception): pass

_stderr_tail=[]

def _crash_reason():
    text='\n'.join(_stderr_tail)
    if not text:return ''
    if 'No module named' in text:
        module=text.split('No module named',1)[1].strip().split()[0].strip("'\"")
        return f'A required package ({module}) is missing from its Python environment.'
    if 'did not find executable' in text or 'Unable to create process' in text:
        return 'Its Python environment points to a Python that is not on this computer.'
    last=[line for line in _stderr_tail if line.strip()]
    return f'Last error: {last[-1][:200]}' if last else ''

def component_path():
    configured=os.environ.get('FILEFLOW_SEMANTIC_PATH')
    if configured:return Path(configured)
    # The installer puts the component (its own Python + model) next to FileFlow.exe.
    import sys
    if getattr(sys,'frozen',False):
        bundled=Path(sys.executable).resolve().parent/'components'/'semantic'
        if (bundled/'worker.py').is_file():return bundled
    installed=Path(os.environ.get('LOCALAPPDATA',str(Path.home()))) / 'FileFlow' / 'Components' / 'semantic'
    if (installed/'worker.py').is_file():return installed
    return Path(__file__).resolve().parents[2]/'fileflow-semantic'

def _venv_base_ok(python):
    """A venv's python.exe only works if the Python it was made from exists on this PC."""
    cfg=python.parent.parent/'pyvenv.cfg'
    if not cfg.is_file():return True            # Not a venv (portable runtime).
    try:
        for line in cfg.read_text(encoding='utf-8',errors='replace').splitlines():
            key,_,value=line.partition('=')
            if key.strip().lower()=='home':return Path(value.strip()).is_dir()
    except OSError:return False
    return True

def runtime_candidates(root):
    # A portable runtime first, then a venv made on this computer (.venv-<COMPUTERNAME>), then .venv.
    # The FileFlow folder moves between PCs, and a venv only works on the PC that created it.
    machine=os.environ.get('COMPUTERNAME','').strip()
    names=['runtime/python.exe']
    if machine:names.append(f'.venv-{machine}/Scripts/python.exe')
    names.append('.venv/Scripts/python.exe')
    return [root/name for name in names]

def runtime_path(root):
    existing=[path for path in runtime_candidates(root) if path.is_file()]
    for path in existing:
        if _venv_base_ok(path):return path
    return existing[0] if existing else root/'.venv/Scripts/python.exe'

def runtime_problem(root):
    """Plain-language reason the worker can't start, or None."""
    path=runtime_path(root)
    if not path.is_file():return 'The semantic component has no Python environment on this computer.'
    if not _venv_base_ok(path):
        return ('The semantic component was set up on another computer and its Python environment '
                'does not work here. Run fileflow-app\\setup-this-pc.bat once on this computer.')
    return None

def status():
    root=component_path()
    model=root/'model'
    has_model=any((model/name).is_file() for name in ('onnx/model.onnx','onnx/model_qint8.onnx','model.safetensors'))
    return {'installed':(root/'manifest.json').is_file() and (root/'worker.py').is_file() and runtime_path(root).is_file() and has_model and (model/'tokenizer.json').is_file()}

def configure(device=None):
    """Apply the user's device choice. The worker restarts on its next use if it changed."""
    device=device if device in ('auto','cpu','gpu') else 'auto'
    with _lock:
        if device!=_config['device']:
            _config['device']=device
            stop()

def stop():
    global _process
    with _lock:
        if _process is not None:
            if _process.poll() is None:
                if os.name == 'nt':
                    subprocess.run(['taskkill','/PID',str(_process.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=10)
                else:
                    _process.kill()
                _process.wait(timeout=10)
            _process=None
            _worker.clear()

atexit.register(stop)

def stop_if_idle(seconds):
    """Release the model's memory when nothing has used it for a while."""
    if _lock.acquire(blocking=False):
        try:
            if _process is not None and time.monotonic()-_last_used>seconds:stop()
        finally:_lock.release()

def set_background_priority(background):
    """Lower the worker's CPU priority while preparing in the background (Windows)."""
    if os.name!='nt' or _process is None or _process.poll() is not None:return
    try:
        import ctypes
        ctypes.windll.kernel32.SetPriorityClass(int(_process._handle),0x4000 if background else 0x20)
    except Exception:
        pass

def read_response(cancel,kill_on_cancel=True):
    """Wait for the worker's reply. Without kill_on_cancel, an in-flight batch finishes first."""
    deadline=time.monotonic()+180;cancelled=False
    while time.monotonic()<deadline:
        if not cancelled and cancel():
            if kill_on_cancel:stop();raise Cancelled()
            cancelled=True
        try:
            response=_responses.get(timeout=.1)
            if response is None:raise RuntimeError('Semantic component stopped unexpectedly.')
            if response.get('error'):raise RuntimeError(response['error'])
            if cancelled:raise Cancelled()
            return response
        except queue.Empty:
            if _process is None or _process.poll() is not None:raise RuntimeError('Semantic component is unavailable.')
    stop();raise RuntimeError('Semantic component timed out.')

def _start(cancel,kill_on_cancel):
    global _process,_responses
    if not status()['installed']:raise RuntimeError('Semantic search is not installed. The optional component must be prepared first.')
    root=component_path()
    problem=runtime_problem(root)
    if problem:raise RuntimeError(problem)
    _responses=queue.Queue();responses=_responses
    # The worker remembers which processor is fastest on this PC in this file (auto mode).
    probe=Path(os.environ.get('LOCALAPPDATA',str(Path.home())))/'FileFlow'/'Semantic'/'device-probe.json'
    env={**os.environ,'FILEFLOW_SEMANTIC_DEVICE':_config['device'],'FILEFLOW_SEMANTIC_PROBE_FILE':str(probe)}
    _process=subprocess.Popen([str(runtime_path(root)),'-u',str(root/'worker.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',errors='replace',env=env,cwd=str(root),creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    process=_process
    def reader():
        try:
            for line in process.stdout:
                try:responses.put(json.loads(line))
                except ValueError:pass
        finally:responses.put(None)
    threading.Thread(target=reader,daemon=True).start()
    tail=_stderr_tail;tail.clear()
    def drain():
        # Keep the last lines of the worker's error output so a crash can say why.
        try:
            for line in process.stderr:
                tail.append(line.rstrip())
                del tail[:-20]
        except (OSError,ValueError):pass
    threading.Thread(target=drain,daemon=True).start()
    try:ready=read_response(cancel,kill_on_cancel)
    except RuntimeError as error:
        time.sleep(.2)
        reason=_crash_reason()
        if reason:raise RuntimeError(f'{error} {reason}') from None
        raise
    if not ready.get('ready'):raise RuntimeError('Semantic model failed to initialise.')
    _worker.clear();_worker.update(ready)
    # Protocol 1 workers (torch only) do not report their model file.
    _worker.setdefault('model','model.safetensors');_worker.setdefault('backend','torch');_worker.setdefault('device','cpu')
    _progress.update(device=_worker['device'],backend=_worker['backend'],fallback=_worker.get('fallback'))

def request(payload,cancel,kill_on_cancel=True):
    global _last_used
    with _lock:
        if _process is None or _process.poll() is not None:_start(cancel,kill_on_cancel)
        _process.stdin.write(json.dumps(payload,ensure_ascii=True)+'\n');_process.stdin.flush()
        try:return read_response(cancel,kill_on_cancel)
        finally:_last_used=time.monotonic()

def model_id():
    """Cache key for the vectors the running worker produces."""
    manifest=json.loads((component_path()/'manifest.json').read_text(encoding='utf-8'))
    digest=manifest.get('modelFiles',{}).get(_worker.get('model','model.safetensors'))
    if not digest:raise RuntimeError('The semantic component manifest has no checksum for its model.')
    return digest[:16]

def _read_blocks(path):
    from .text_index import get_blocks
    from .semantic_passages import group_blocks
    # Text comes from the shared local index, so files already searched are not re-read.
    return group_blocks(get_blocks(path),table=path.suffix.lower() in ('.csv','.xlsx','.xls','.xlsm','.xlsb','.ods'))

class _ReadAhead:
    """Reads the next files' text on helper threads while the model embeds the current file,
    so the processor and the model are busy at the same time instead of taking turns."""
    def __init__(self,files,needs_work,ahead=None):
        from concurrent.futures import ThreadPoolExecutor
        workers=max(1,min(4,(os.cpu_count() or 2)//4))
        self._files=files;self._needs=needs_work;self._ahead=ahead or workers+1;self._jobs={}
        self._pool=ThreadPoolExecutor(max_workers=workers,thread_name_prefix='semantic-read')
    def advance(self,index):
        for path in self._files[index+1:index+1+self._ahead]:
            if path in self._jobs:continue
            try:
                if not self._needs(path):self._jobs[path]=None;continue
            except Exception:
                self._jobs[path]=None;continue
            self._jobs[path]=self._pool.submit(_read_blocks,path)
    def blocks(self,path):
        job=self._jobs.pop(path,None)
        return job.result() if job is not None else _read_blocks(path)
    def close(self):
        self._pool.shutdown(wait=False,cancel_futures=True)

def _prepare(path,cancel,kill_on_cancel=True,read_ahead=None):
    """Extract, group and embed one file. Returns (locations, texts, float16 vectors)."""
    import numpy as np
    blocks=read_ahead.blocks(path) if read_ahead is not None else _read_blocks(path)
    if cancel():raise Cancelled()
    locations=[];texts=[];vectors=[]
    pending=[];pending_chars=0
    def flush():
        nonlocal pending,pending_chars
        if not pending:return
        encoded=request({'op':'passages','blocks':pending},cancel,kill_on_cancel)
        locations.extend(encoded['locations']);texts.extend(encoded['texts']);vectors.extend(encoded['vectors'])
        _progress.update(passages=len(texts))
        pending=[];pending_chars=0
    for block in blocks:
        if cancel():raise Cancelled()
        pending.append(block);pending_chars+=len(block['text'])
        if len(pending)>=REQUEST_BLOCKS or pending_chars>=REQUEST_CHARS:flush()
    flush()
    matrix=np.asarray(vectors,dtype=np.float16).reshape(len(texts),-1) if texts else np.zeros((0,0),dtype=np.float16)
    return locations,texts,matrix

def _stamp(info):
    from .semantic_passages import VERSION
    return f'{info.st_mtime_ns}:{info.st_size}:{VERSION}'

def _load_or_prepare(cache,path,info,cancel,kill_on_cancel=True,read_ahead=None):
    """Return (matrix, short, texts_if_not_stored, cache_hit) for one file."""
    import numpy as np
    from . import semantic_cache
    from .semantic_relevance import is_short
    stamp=_stamp(info)
    cached=semantic_cache.lookup(cache,str(path))
    if cached and cached[0]==stamp:
        count=cached[1]
        matrix=np.frombuffer(cached[2],dtype=np.float16).reshape(count,-1) if count else np.zeros((0,0),dtype=np.float16)
        return matrix,np.frombuffer(cached[3],dtype=np.uint8).astype(bool),None,True
    _progress.update(stage='preparing',passages=0)
    locations,texts,matrix=_prepare(path,cancel,kill_on_cancel,read_ahead)
    short=np.fromiter((is_short(text) for text in texts),dtype=bool,count=len(texts))
    if cancel():raise Cancelled()
    semantic_cache.put(cache,str(path),stamp,locations,texts,matrix.tobytes(),short.astype(np.uint8).tobytes())
    stored=semantic_cache.lookup(cache,str(path)) is not None
    # A file too large for the quota is still searchable this time, from memory.
    return matrix,short,(None if stored else dict(enumerate(zip(locations,texts)))),False

def _needs_prepare(cache,path,options=None):
    """True when a file is not in the cache yet (or changed). Main thread only: uses the cache connection."""
    from . import semantic_cache
    info=path.stat()
    if options is not None and _skip(info,options):return False
    stamp=semantic_cache.stamp(cache,str(path))
    return stamp!=_stamp(info)

def _open_cache(owner):
    """Open the cache for the running worker's model; call after a first request."""
    from . import semantic_cache
    local=semantic_cache.directory(owner)
    local.mkdir(parents=True,exist_ok=True)
    # Cache is local, account-partitioned and keyed by the exact model file in use.
    return semantic_cache.connect(local/semantic_cache.database_name(model_id()))

def _skip(info,options):
    days={'24h':1,'week':7,'month':30,'year':365}.get(options.get('date_filter'))
    size=options.get('size_filter','any');age=(time.time()-info.st_mtime)/86400;mb=info.st_size/1048576
    return bool((days and age>days) or (size=='small' and mb>=1) or (size=='medium' and not 1<=mb<10) or (size=='large' and not 10<=mb<=100) or (size=='huge' and mb<=100))

def _group(best,cache,memory,query,limit=None,min_score=None,spread=None):
    """Turn the candidate heap into result files, reading text only for those passages."""
    from . import semantic_cache
    from .semantic_focus import add_terms,rerank
    from .semantic_relevance import MIN_QUERY_MARGIN
    wanted={}
    for _,_,path,_,idx,_ in best:wanted.setdefault(path,[]).append(idx)
    texts={path:memory.get(path) or semantic_cache.passages(cache,path,indexes) for path,indexes in wanted.items()}
    candidates=[]
    for margin,_,path,fmt,idx,similarity in best:
        location,text=texts[path][idx]
        candidates.append({'margin':margin,'similarity':similarity,'path':path,'format':fmt,'location':location,'text':text})
    kept=rerank(query,candidates,limit or len(candidates),MIN_QUERY_MARGIN if min_score is None else min_score,spread)
    groups={}
    for item in kept:
        match={'location':item['location'],'keyword':query,'context':item['text'],'score':item['score'],'similarity':item['similarity'],'semantic':True}
        groups.setdefault(item['path'],{'file':item['path'],'matches':[],'score':item['score'],'_format':item['format']})['matches'].append(match)
    add_terms([m for item in groups.values() for m in item['matches']],query)
    return list(groups.values())

FOCUS_REQUEST_TEXTS=256

def _focus(groups,query,vector,cancel):
    """Mark the sentence of each passage that is closest to the description."""
    from .semantic_focus import add_focus
    matches=sorted((m for item in groups for m in item['matches']),key=lambda m:m['score'],reverse=True)
    def embed(texts):
        vectors=[None]*len(texts)
        for offset in range(0,len(texts),FOCUS_REQUEST_TEXTS):
            if cancel():raise Cancelled()
            blocks=[{'location':offset+i,'text':text} for i,text in enumerate(texts[offset:offset+FOCUS_REQUEST_TEXTS])]
            encoded=request({'op':'passages','blocks':blocks},cancel)
            # A sentence is far below one model window, so each comes back as one passage;
            # the location says which. Texts the model skips stay None.
            for location,values in zip(encoded['locations'],encoded['vectors']):
                if vectors[location] is None:vectors[location]=values
        return vectors
    add_focus(matches,query,vector,embed,model_key=_worker.get('model',''))

def _public(groups):
    return [{k:v for k,v in item.items() if k!='_format'} for item in groups]

def search(paths,keywords,extensions,options,progress,cancel,owner):
    from .search.utils import validate_file_selection
    from .log_contract import file_format,safe_error,semantic_runtime
    from . import semantic_cache
    from .semantic_relevance import score_passages
    started=time.perf_counter()
    elapsed=lambda since:round((time.perf_counter()-since)*1000,3)
    _progress.update(stage='discovering',filesDone=0,filesTotal=0,passages=0)
    metrics={'filesProcessed':0,'filesFailed':0,'filesSkipped':0,'filesMatched':0,'passages':0,'cacheHits':0,'cacheMisses':0,
             'processingMs':0,'prepareMs':0,'scoringMs':0,'passagesPrepared':0,'passagesScored':0,'firstResultMs':None}
    problems=[];files=sorted(validate_file_selection(paths,extensions,metrics,problems,skip_junk=options.get('skip_junk',True) is not False));_progress.update(filesTotal=len(files));results=[];errors=[];formats={};best=[];serial=0
    metrics['discoveryMs']=elapsed(started)
    def diagnostics():
        # Counts and timings only: never the description, paths, file names or passages.
        metrics['engineMs']=elapsed(started)
        for key in ('processingMs','prepareMs','scoringMs'):metrics[key]=round(metrics[key],3)
        return {'metrics':metrics,'formats':list(formats.values()),'errors':errors[:64],'config':semantic_runtime(_worker)}
    query=' '.join(str(word).strip() for word in keywords if str(word).strip())
    if not query: return {'files':[],'error':'Enter a description to search for.'}
    cache=None;hits=[];memory={};read_ahead=None
    with _lock:
        try:
            _progress.update(stage='loading model')
            metrics['warmStart']=_process is not None and _process.poll() is None
            set_background_priority(False)
            model_started=time.perf_counter()
            encoded_query=request({'op':'query','text':query},cancel)
            metrics['modelLoadMs']=elapsed(model_started)
            cache=_open_cache(owner)
            vector=encoded_query['vectors'][0]
            reference=encoded_query['reference']
            limit=max(1,min(100,int(options.get('semantic_limit',20))))
            from .semantic_focus import LEXICAL_BONUS
            from .semantic_relevance import MIN_QUERY_MARGIN
            # The model's candidates; the final choice adds word overlap (semantic_focus.rerank),
            # so passages up to LEXICAL_BONUS below the cut-off are kept for that step.
            min_margin=MIN_QUERY_MARGIN-LEXICAL_BONUS
            pool=max(100,limit*5)
            from .semantic_relevance import LibrarySpread
            spread=LibrarySpread()
            last_snapshot=time.monotonic();changed=False
            read_ahead=_ReadAhead(files,lambda p:_needs_prepare(cache,p,options))
            for index,path in enumerate(files):
                if cancel():raise Cancelled()
                read_ahead.advance(index)
                fmt=file_format(path);bucket=formats.setdefault(fmt,{'format':fmt,'processed':0,'failed':0,'matched':0,'passages':0,'processingMs':0});file_started=time.perf_counter()
                try:
                    info=path.stat()
                    if _skip(info,options):
                        metrics['filesSkipped']+=1;continue
                    matrix,short,in_memory,hit=_load_or_prepare(cache,path,info,cancel,read_ahead=read_ahead)
                    if hit:metrics['cacheHits']+=1;hits.append(str(path))
                    else:metrics['cacheMisses']+=1;metrics['prepareMs']+=elapsed(file_started);metrics['passagesPrepared']+=len(matrix)
                    metrics['passagesScored']+=len(matrix);scoring_started=time.perf_counter()
                    if in_memory:memory[str(path)]=in_memory
                    metrics['filesProcessed']+=1;bucket['processed']+=1
                    _progress.update(stage='ranking')
                    indexes,margins,similarities=score_passages(vector,reference,matrix,short,min_margin,spread)
                    for idx,score,similarity in zip(indexes.tolist(),margins.tolist(),similarities.tolist()):
                        # Rank by query-specific relevance, not confidence percentages.
                        serial+=1;changed=True;heapq.heappush(best,(score,serial,str(path),fmt,idx,similarity))
                        if len(best)>pool:heapq.heappop(best)
                    metrics['scoringMs']+=elapsed(scoring_started)
                except Cancelled:raise
                except Exception as exc:
                    metrics['filesFailed']+=1;metrics['filesProcessed']+=1;bucket['failed']+=1;bucket['processed']+=1
                    errors.append(safe_error(exc,'extraction',fmt));from .search.worker import failure_reason;results.append({'file':str(path),'matches':[],'error':f'This file could not be prepared for semantic search: {exc}','reason':failure_reason(exc)})
                finally:
                    spent=elapsed(file_started);metrics['processingMs']+=spent;bucket['processingMs']=round(bucket['processingMs']+spent,3)
                    _progress.update(filesDone=index+1)
                    percent=min(95,round((index+1)/max(1,len(files))*95))
                    # Show the best passages found so far while slower files are still being prepared.
                    if changed and index+1<len(files) and time.monotonic()-last_snapshot>=SNAPSHOT_SECONDS:
                        progress(percent,snapshot=_public(_group(best,cache,memory,query,limit,spread=spread)))
                        if metrics['firstResultMs'] is None:metrics['firstResultMs']=elapsed(started)
                        last_snapshot=time.monotonic();changed=False
                    else:
                        progress(percent)
            groups=_group(best,cache,memory,query,limit,spread=spread)
            if groups:
                # Show the ranked results now; the closest sentences are marked a moment later.
                progress(96,snapshot=_public(groups))
                if metrics['firstResultMs'] is None:metrics['firstResultMs']=elapsed(started)
                _progress.update(stage='highlighting')
                try:_focus(groups,query,vector,cancel)
                except Cancelled:raise
                except Exception as exc:
                    # Highlights are a convenience: the results stand without them.
                    errors.append(safe_error(exc,'search'))
            for item in groups:
                formats[item['_format']]['passages']+=len(item['matches']);formats[item['_format']]['matched']+=1
            metrics['filesMatched']=len(groups);metrics['passages']=sum(len(item['matches']) for item in groups)
            for problem in problems:
                errors.append(problem.pop('_diagnostic'));results.append(problem)
            results=_public(groups)+results
            if groups and metrics['firstResultMs'] is None:metrics['firstResultMs']=elapsed(started)
            progress(100)
            return {'files':results,'cancelled':False,'diagnostics':diagnostics()}
        except Cancelled:
            return {'files':[],'cancelled':True,'diagnostics':diagnostics()}
        finally:
            if read_ahead is not None:read_ahead.close()
            if cache is not None:
                try:semantic_cache.touch(cache,hits)
                finally:cache.close()
            _progress.update(stage='finishing')
            semantic_cache.maintain(owner)
            _progress.update(stage='idle')

def prepare(paths,owner,cancel,on_progress=None):
    """Prepare files ahead of time so later searches skip the slow step.

    Used by background preparation: lower priority, and a cancel lets the
    current batch finish instead of restarting the model.
    """
    from .search.utils import validate_file_selection
    from . import semantic_cache
    counts={'files':0,'prepared':0,'cached':0,'failed':0}
    files=sorted(validate_file_selection(paths,None,{}))
    counts['files']=len(files)
    with _lock:
        cache=None;fresh=[];read_ahead=None
        try:
            _progress.update(stage='loading model')
            request({'op':'ping'},cancel,kill_on_cancel=False)
            cache=_open_cache(owner)
            set_background_priority(True)
            read_ahead=_ReadAhead(files,lambda p:_needs_prepare(cache,p),ahead=1)
            for index,path in enumerate(files):
                if cancel():raise Cancelled()
                read_ahead.advance(index)
                try:
                    info=path.stat()
                    cached=semantic_cache.lookup(cache,str(path))
                    if cached and cached[0]==_stamp(info):
                        counts['cached']+=1;fresh.append(str(path))
                    else:
                        _load_or_prepare(cache,path,info,cancel,kill_on_cancel=False,read_ahead=read_ahead)
                        counts['prepared']+=1
                except Cancelled:raise
                except Exception:
                    counts['failed']+=1
                if on_progress:on_progress(index+1,len(files))
            return {**counts,'cancelled':False}
        except Cancelled:
            return {**counts,'cancelled':True}
        finally:
            if read_ahead is not None:read_ahead.close()
            set_background_priority(False)
            if cache is not None:
                # Chosen folders stay prepared: their entries do not expire while still present.
                try:semantic_cache.touch(cache,fresh)
                finally:cache.close()
            semantic_cache.maintain(owner)
            _progress.update(stage='idle')
