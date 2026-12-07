"""Update public price history, then build a single static dashboard snapshot."""
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sqlite3
import time
from urllib.error import HTTPError

import ranking
import sources

ROOT = Path(__file__).resolve().parent
STRICT = 'buff_case_asks'
DAILY = 'buff_daily_reference'
COLUMNS = {
    STRICT: 'day TEXT,name TEXT,cash REAL,gross REAL,volume INTEGER,cash_at TEXT,steam_at TEXT,source TEXT',
    DAILY: 'day TEXT,name TEXT,cash REAL,gross REAL,volume INTEGER,steam_at TEXT,steam_commit TEXT,fetched_at TEXT',
}
ERRORS = (OSError, ValueError, KeyError, TypeError, EOFError)


def load_history():
    db = sqlite3.connect(':memory:')
    for table, fields in COLUMNS.items():
        db.execute(f'CREATE TABLE {table} ({fields}, PRIMARY KEY(day,name))')
        with (ROOT/'history'/f'{table}.csv').open(encoding='utf8', newline='') as f:
            rows = csv.reader(f)
            assert next(rows) == [col.split()[0] for col in fields.split(',')]
            db.executemany(f'INSERT INTO {table} VALUES (?,?,?,?,?,?,?,?)', rows)
    return db


def write_history(db):
    for table in COLUMNS:
        path = ROOT/'history'/f'{table}.csv'
        tmp = path.with_suffix('.tmp')
        rows = db.execute(f'SELECT * FROM {table} ORDER BY day,name')
        with tmp.open('w',encoding='utf8',newline='') as f:
            writer = csv.writer(f,lineterminator='\n')
            writer.writerow([col[0] for col in rows.description])
            writer.writerows(rows)
        tmp.replace(path)


def price_overview(name):
    query = sources.urlencode(dict(appid=730,country='US',currency=1,market_hash_name=name))
    at, row = sources.read_json('https://steamcommunity.com/market/priceoverview/?'+query)
    match = sources.re.fullmatch(r'\$(\d+)\.(\d{2})', str(row.get('lowest_price')))
    if not match or row.get('success') is not True:
        raise ValueError('missing USD ask')
    return at, {'ask':int(match[1])*100+int(match[2]), 'bid':None,
                'volume':sources.positive_int(str(row.get('volume','')).replace(',',''))}


def update(clock, db, snapshot):
    market = snapshot['market']
    items = {r['name']:r for r in market['case_live']}
    volumes = {r['name']:r for r in market['cases']}
    day = clock.astimezone(sources.SHANGHAI).date().isoformat()
    updated = set()
    for source in ('buff','csfloat'):
        try:
            at, prices = sources.cash_quotes(source)
            for name, p in prices.items():
                previous = items[name].get(source)
                if p.get('cents') and at <= clock and (not previous or at>=datetime.fromisoformat(previous['at'])):
                    items[name][source] = dict(p,at=at.isoformat())
        except ERRORS as e:
            print(source,type(e).__name__)
    limited = False
    for name, item in items.items():
        current = datetime.now(timezone.utc)
        if not limited:
            try:
                at, quote = price_overview(name)
                if at<=datetime.now(timezone.utc) and quote['ask']>0 and (not item.get('steam') or at>=datetime.fromisoformat(item['steam']['at'])):
                    item['steam'] = dict(quote,at=at.isoformat())
                    if quote['volume']:
                        volumes[name] = dict(name=name,volume=quote['volume'],at=at.isoformat(),cents=None)
            except HTTPError as e:
                limited = e.code==429
                print('steam',name,e.code)
            except ERRORS as e:
                print('steam',name,type(e).__name__)
            time.sleep(.6)
        cash = item.get('buff')
        if name not in sources.CASES or not cash:
            continue
        published = datetime.fromisoformat(cash['at'])
        if published.astimezone(sources.SHANGHAI).date().isoformat()!=day:
            continue
        def usable(stamp,volume):
            return (sources.positive(volume) and volume>=1000 and stamp<=datetime.now(timezone.utc)
                    and stamp.astimezone(sources.SHANGHAI).date().isoformat()==day
                    and abs(stamp-published)<=timedelta(hours=8))
        book = item.get('steam',{})
        offer = None
        if book.get('ask') and usable(datetime.fromisoformat(book['at']),book.get('volume')):
            offer = (datetime.fromisoformat(book['at']),book['ask']/100,book['volume'],'steam_overview')
        else:
            try:
                _, archive = sources.steam_history(name)
                options = [q for q in archive.get(day,[]) if usable(q[0],q[2])]
                if options:
                    offer = (*min(options,key=lambda q:abs(q[0]-published)),'buff_steam_archive')
            except ERRORS as e:
                print('archive',name,type(e).__name__)
        if offer:
            stamp,gross,volume,provider = offer
            db.execute(f'INSERT INTO {STRICT} VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(day,name) DO UPDATE '
                       'SET cash=excluded.cash,gross=excluded.gross,volume=excluded.volume,cash_at=excluded.cash_at,'
                       'steam_at=excluded.steam_at,source=excluded.source WHERE excluded.cash_at>=cash_at '
                       'AND excluded.steam_at>=steam_at',
                       (day,name,cash['cents']/100,gross,volume,cash['at'],stamp.isoformat(),provider))
            updated.add(name)

    yesterday = (clock.astimezone(sources.SHANGHAI).date()-timedelta(days=1)).isoformat()
    if db.execute(f'SELECT COUNT(*) FROM {DAILY} WHERE day=?',(yesterday,)).fetchone()[0] < len(sources.CASES):
        try:
            commit = json.loads(sources.read('https://api.github.com/repos/'+sources.STEAM_REPO+'/commits/HEAD'))['sha']
            if not sources.re.fullmatch('[0-9a-f]{40}',commit): raise ValueError('invalid commit')
            with ThreadPoolExecutor(max_workers=3) as pool:
                jobs=[pool.submit(sources.quotes,n,commit,clock) for n in sources.CASES]
                for job in jobs:
                    try: db.executemany(f'INSERT OR IGNORE INTO {DAILY} VALUES (?,?,?,?,?,?,?,?)',job.result())
                    except ERRORS as e: print('daily',type(e).__name__)
        except ERRORS as e:
            print('daily reference',type(e).__name__)
    stamp = datetime.now(timezone.utc)
    market['cases'] = list(volumes.values())
    for key, refs in [('buff_timing',False),('buff_reference',True)]:
        market[key] = ranking.display_summary(db,stamp,refs)
    market['buff_error'] = '' if len(updated)>=2 else '本轮双边报价未齐，保留已有记录'
    snapshot['checked_at'] = stamp.isoformat()
    print('Matched BUFF/Steam cases:',len(updated),'Index:',market['buff_reference']['current'])


if __name__=='__main__':
    path=ROOT/'site'/'market.json'
    snapshot=json.loads(path.read_text(encoding='utf8'))
    db=load_history()
    update(datetime.now(timezone.utc),db,snapshot)
    write_history(db)
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(snapshot,ensure_ascii=False,allow_nan=False,indent=1)+'\n',encoding='utf8')
    temp.replace(path)

