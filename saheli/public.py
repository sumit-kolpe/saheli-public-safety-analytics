"""Chicago retrospective research stream. Never union with participant telemetry."""
from .core import Path, SQL, check, db, digest, duckdb, export, fingerprint, query, quote, read, row, write
from datetime import timedelta

def ingest(source,work):
    import csv
    source=Path(source)
    with source.open(encoding='utf-8-sig',newline='') as f:
        cols=next(csv.reader(f))
    required={'ID','Date','Updated On','Community Area','Domestic'}
    check(required<=set(cols) and len(cols)==len(set(cols)),f'Missing or duplicate columns: {required-set(cols)}')
    source_hash=digest(source)
    key=fingerprint(source_hash,digest(SQL/'chicago.sql'),digest(SQL/'public_mart.sql'),digest(__file__),duckdb.__version__)
    folder=work/'chicago'/key[:16]
    data=folder/'clean.parquet'
    reject=folder/'exclusions.parquet'
    panel=folder/'weeks.parquet'
    manifest=folder/'manifest.json'
    if manifest.is_file():
        m=read(manifest)
        if m['id']==key and all(p.is_file() and digest(p)==m['files'][p.name] for p in (data,reject,panel)):
            return m,folder
    with db() as c:
        c.execute(query('chicago',source=quote(source)))
        stats=row(c,"""SELECT count(*) AS input_rows, countif(disposition='accepted') AS accepted,
          countif(disposition='parse') AS malformed,countif(disposition='duplicate') AS duplicates,
          countif(disposition='area') AS invalid_area,
          min(day) AS first_day,max(day) AS last_day,max(revision_day) AS last_revision,
          countif(domestic) AS flagged_input, countif(revision_day-day>21) AS revised_late FROM typed""")
        check(stats['accepted']>=stats['input_rows']*.995,'More than 0.5% of records rejected')
        check(stats['input_rows']==sum(stats[k] for k in ['accepted','malformed','duplicates','invalid_area']),'Unreconciled input')
        first=stats['first_day'];last=stats['last_day']
        check(first is not None and last is not None,'No dated events')
        # Exclude the first calendar day and a final 21-day maturity buffer.
        lo=first+timedelta(days=7-first.weekday())
        hi=last-timedelta(days=21+last.weekday())
        check((hi-lo).days>=144*7,'Need 144 full weeks plus boundary buffers')
        export(c,"SELECT * EXCLUDE(disposition) FROM typed WHERE disposition='accepted' ORDER BY day,area,event_id",data)
        export(c,"SELECT event_id,disposition FROM typed WHERE disposition<>'accepted'",reject)
        c.execute(f'CREATE TEMP VIEW clean AS SELECT * FROM read_parquet({quote(data)})')
        count=c.execute("SELECT count(DISTINCT day) FROM clean WHERE day>=? AND day<?",[lo,hi]).fetchone()[0]
        check(count==(hi-lo).days,'Calendar gap detected. Refusing to interpret missing days as zero.')
        export(c,query('public_mart',lo=quote(lo),hi=quote(hi)),panel)
        stats.update(row(c,f"""SELECT count(*) AS panel_rows, count(DISTINCT week_start) AS weeks,
             sum(target)::BIGINT AS flags,sum(reports)::BIGINT AS reports,countif(target=0) AS zero_cells,
             countif(target>reports OR target<0) AS invalid_counts FROM read_parquet({quote(panel)})"""))
        check(stats['weeks']*77==stats['panel_rows'] and stats['invalid_counts']==0,'Panel constraint failed')
        check(stats['flags']==c.execute('SELECT count(*) FROM clean WHERE domestic AND day>=? AND day<?',[lo,hi]).fetchone()[0],'Flag total mismatch')
        stats['last_day_rows']=c.execute('SELECT count(*) FROM typed WHERE day=?',[last]).fetchone()[0]
        stats['area_count']=c.execute('SELECT count(DISTINCT area) FROM clean WHERE day>=? AND day<?',[lo,hi]).fetchone()[0]
        check(stats['area_count']==77,'Incomplete service geography')
        check(digest(source)==source_hash,'Source changed while reading')
        write(manifest,stats|dict(id=key,sha256=source_hash,source_bytes=source.stat().st_size,
             first_week=lo,exclusive_end=hi,files={f.name:digest(f) for f in [data,reject,panel]}))
    return read(manifest),folder
