import os, json, hashlib, time
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timezone

for variable in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ[variable]='2'
import duckdb

ROOT=Path(__file__).resolve().parents[1]
SQL=ROOT/'sql'

def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')

def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def fingerprint(*items):
    return hashlib.sha256('|'.join(map(str,items)).encode()).hexdigest()

def write(path,data):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_name(path.name+'.partial')
    tmp.write_text(data if isinstance(data,str) else json.dumps(data,indent=2,allow_nan=False,default=str),encoding='utf8')
    os.replace(tmp,path)

def read(path):
    return json.loads(Path(path).read_text(encoding='utf8'))

def check(ok,why):
    if not ok:raise ValueError(why)

def db():
    return duckdb.connect(config={'threads':3,'memory_limit':'550MB','preserve_insertion_order':False})

def quote(x):
    return "'"+str(x).replace("\\","/").replace("'","''")+"'"

def export(c,select,path):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.pending')
    c.execute(f"COPY ({select}) TO {quote(tmp)} (FORMAT PARQUET, COMPRESSION ZSTD, ROW_GROUP_SIZE 50000)")
    os.replace(tmp,path)

def query(name,**parts):
    return (SQL/(name+'.sql')).read_text(encoding='utf8').format(**parts)

def row(c,sql):
    cursor=c.execute(sql)
    return dict(zip([col[0] for col in cursor.description],cursor.fetchone()))

class Run:
    def __init__(self,folder):
        self.path=Path(folder)
        self.path.mkdir(parents=True,exist_ok=True)
        self.uid=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        self.steps=[]

    def log(self,record):
        with (self.path/'audit.jsonl').open('a',encoding='utf8') as f:
            f.write(json.dumps(record|{'run':self.uid,'utc':stamp()},default=str)+'\n')

    @contextmanager
    def step(self,name):
        t=time.perf_counter()
        self.log({'stage':name,'state':'started'})
        print(f'Running {name}',flush=True)
        try:
            yield
        except BaseException as e:
            self.log({'stage':name,'state':'failed','reason':repr(e)})
            raise
        rec={'stage':name,'state':'passed','seconds':round(time.perf_counter()-t,3)}
        self.log(rec)
        self.steps.append(rec)
        print(rec,flush=True)
