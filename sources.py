from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import gzip
import hashlib
import json
import math
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

SHANGHAI = timezone(timedelta(hours=8))
EPOCH = date(1970, 1, 1)
RAW = 'https://raw.githubusercontent.com/'
STEAM_REPO = 'blackjakk/skin-market-lab'
IDS = {'Revolution Case': (176358765, 921379), 'Recoil Case': (176321160, 900464), 'Dreams & Nightmares Case': (176288467, 886606), 'Fracture Case': (176185874, 781534), 'Snakebite Case': (176240926, 857515), 'Clutch Case': (175966708, 45237), 'Prisma Case': (176042493, 769121), 'Prisma 2 Case': (176118270, 779175), 'Gallery Case': (176460428, 967941), 'Fever Case': (176506126, 1115500)}
ITEMS = tuple(IDS)
CASES = ('Revolution Case', 'Recoil Case', 'Fracture Case', 'Snakebite Case', 'Clutch Case', 'Prisma Case', 'Prisma 2 Case', 'Gallery Case')

def read(url):
    req = Request(url, headers={'User-Agent': 'SteamBalance-CaseHistory/1'})
    with urlopen(req, timeout=20) as response:
        raw = response.read(128_000_001)
    if len(raw) > 128_000_000:
        raise ValueError('报价文件超过限制')
    return raw


def positive(n):
    return type(n) in (float, int) and math.isfinite(n) and n > 0


def steam_history(name):
    slug = re.sub('[^a-zA-Z0-9]+', '_', name).strip('_')
    fingerprint = hashlib.sha1(name.encode()).hexdigest()[:8]
    path = f'{STEAM_REPO}/HEAD/data/history/{slug}-{fingerprint}.jsonl'
    days = {}
    for line in read(RAW + path).splitlines():
        row = json.loads(line)
        if row.get('src') != 'steam' or not positive(row.get('lowest')) or not positive(row.get('t')):
            continue
        at = datetime.fromtimestamp(row['t'] / 1000, SHANGHAI)
        days.setdefault(at.date().isoformat(), []).append((at, row['lowest'], row.get('vol')))
    return name, days

def read_source(filename):
    url = 'https://prices.csgotrader.app/latest/' + filename + '.json'
    request = Request(url, headers={'Accept':'application/json','Accept-Encoding':'gzip'})
    with urlopen(request, timeout=15) as response:
        if response.headers.get_content_type() != 'application/json':
            raise ValueError('公开源未返回 JSON')
        stamp = parsedate_to_datetime(response.headers['Last-Modified'])
        stream = gzip.GzipFile(fileobj=response) if response.headers.get('Content-Encoding') == 'gzip' else response
        raw = stream.read(16_000_001)
    if len(raw) > 16_000_000:
        raise ValueError('公开价格文件超过限制')
    prices = json.loads(raw)
    if not isinstance(prices, dict) or not stamp.tzinfo:
        raise ValueError('文件结构或日期异常')
    return stamp.astimezone(timezone.utc), {n:prices[n] for n in ITEMS if n in prices}

def positive_int(v):
    if isinstance(v, str) and v.isascii() and v.isdecimal():
        v = int(v)
    return v if type(v) is int and 0 < v < 1_000_000_000 else None


def read_json(url):
    request = Request(url, headers={'User-Agent':'SteamBalanceResearch/1.0','Accept':'application/json',
                                    'Accept-Encoding':'gzip'})
    with urlopen(request, timeout=10) as response:
        stream = gzip.GzipFile(fileobj=response) if response.headers.get('Content-Encoding') == 'gzip' else response
        raw = stream.read(16_000_001)
        if len(raw) > 16_000_000:
            raise ValueError('报价文件过大')
        if response.headers.get('Last-Modified'):
            stamp = parsedate_to_datetime(response.headers['Last-Modified'])
        else:
            received = datetime.now(timezone.utc)
            stamp = min(parsedate_to_datetime(response.headers['Date']),
                        received - timedelta(seconds=int(response.headers.get('Age','0'))))
        return stamp, json.loads(raw)


def cash_quotes(source):
    if source == 'buff':
        stamp, quotes = read_source('buff163')
        result = {}
        for name, row in quotes.items():
            price = (row.get('starting_at') or {}).get('price')
            if type(price) in (float,int) and math.isfinite(price) and price > 0:
                result[name] = positive_int(round(price * 100))
    else:
        stamp, quotes = read_json('https://csfloat.com/api/v1/listings/price-list')
        result = {r['market_hash_name']:positive_int(r.get('min_price')) for r in quotes
                  if r.get('market_hash_name') in IDS and positive_int(r.get('quantity'))}
    if not any(result.values()):
        raise ValueError('缺少现金挂单')
    return stamp, {name:{'cents':result.get(name)} for name in ITEMS}


def book(name):
    query = urlencode(dict(country='US', language='english', currency=1, item_nameid=IDS[name][0], two_factor=0))
    try:
        at, data = read_json('https://steamcommunity.com/market/itemordershistogram?' + query)
        if data.get('success') == 1 and data.get('price_prefix') == '$' and not data.get('price_suffix'):
            ask, bid = positive_int(data.get('lowest_sell_order')), positive_int(data.get('highest_buy_order'))
            if ask:
                return at, {name:{'ask':ask, 'bid':bid}}
    except HTTPError as exc:
        if exc.code not in (400, 404, 410, 500, 502, 503, 504):
            raise
    except (ValueError, TimeoutError):
        pass
    query = urlencode(dict(appid=730, country='US', currency=1, market_hash_name=name))
    at, row = read_json('https://steamcommunity.com/market/priceoverview/?' + query)
    price = re.fullmatch(r'\$(\d+)\.(\d{2})', str(row.get('lowest_price')))
    if row.get('success') is not True or not price:
        raise ValueError('Steam 美元最低挂价未更新')
    cents = positive_int(int(price[1])*100 + int(price[2]))
    if cents is None:
        raise ValueError('无效挂价')
    volume = positive_int(str(row.get('volume','')).replace(',',''))
    return at, {name:{'ask':cents,'bid':None,'volume':volume,'via':'overview'}}

def quotes(name, commit, clock):
    slug = name.lower().replace(' ', '-')
    html = read('https://csgain.com/skins/' + slug).decode('utf-8')
    chart = re.search(r'<script type="application/json" id="sk-chart-data">([^<]+)</script>', html)
    if not chart or 'Buff163' not in html or 'PriceEmpire' not in html or name not in html:
        raise ValueError('Unrecognized BUFF chart: ' + name)
    cash = {}
    for offset, price in json.loads(chart[1])['pts']:
        if type(offset) is int and positive(price):
            cash[(EPOCH + timedelta(days=offset)).isoformat()] = price
    stem = re.sub('[^a-zA-Z0-9]+', '_', name).strip('_')
    fingerprint = hashlib.sha1(name.encode()).hexdigest()[:8]
    url = f'{RAW}{STEAM_REPO}/{commit}/data/history/{stem}-{fingerprint}.jsonl'
    steam = {}
    for line in read(url).splitlines():
        row = json.loads(line)
        if row.get('src') != 'steam' or not all(positive(row.get(k)) for k in ('lowest','t','vol')):
            continue
        at = datetime.fromtimestamp(row['t'] / 1000, timezone.utc)
        day = at.date().isoformat()
        if (day not in cash or row['vol'] < 1000 or at >= clock
                or day != at.astimezone(SHANGHAI).date().isoformat()
                or day >= clock.astimezone(SHANGHAI).date().isoformat()
                or day >= clock.date().isoformat()):
            continue
        # For a date-only BUFF point use the Steam snapshot nearest Shanghai noon.
        distance = abs((at - at.replace(hour=4, minute=0, second=0, microsecond=0)).total_seconds())
        candidate = (distance, at, row['lowest'], row['vol'])
        if day not in steam or candidate < steam[day]:
            steam[day] = candidate
    return [(day, name, cash[day], gross, volume, at.isoformat(), commit, clock.isoformat())
            for day, (_, at, gross, volume) in sorted(steam.items())]
