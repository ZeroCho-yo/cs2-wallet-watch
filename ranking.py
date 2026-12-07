from datetime import datetime, timedelta, timezone
import math
from statistics import median

from sources import SHANGHAI

MIN_CASES = 2
NET_DIVISOR = 1.15

def calendar_periods(today, current, history):
    starts = [('本周', today - timedelta(days=today.weekday())), ('本月', today.replace(day=1)),
              ('本季', today.replace(month=3*((today.month-1)//3)+1, day=1)),
              ('本年', today.replace(month=1, day=1))]
    periods = []
    for label, start in starts:
        elapsed = (today - start).days
        samples = [(d, v) for d,v in history.items() if start.isoformat() <= d < today.isoformat()]
        score = None
        wins = None
        if current is not None and samples:
            wins = sum(value > current and not math.isclose(value, current, rel_tol=1e-9)
                       for _, value in samples)
        if current is None:
            reason = '等待至少 3 种活跃箱子的双边报价'
        elif not elapsed:
            reason = '本期首日，尚无已结束的比较日'
        elif not samples or len(samples) < math.ceil(.9 * elapsed):
            reason = '同期有效历史覆盖不足 90%'
        else:
            score = 100 * wins / len(samples)
            reason = ''
        best = min(samples, key=lambda pair:(pair[1],pair[0])) if samples else None
        periods.append(dict(label=label, start=start.isoformat(), days=elapsed, valid=len(samples),
                            percent=score, wins=wins, reason=reason, best=best))
    return periods

def display_summary(conn, clock, include_reference=False):
    result = summary(conn, clock, include_reference)
    if result['current'] is not None:
        return result
    day = conn.execute('SELECT day FROM buff_case_asks WHERE day<? GROUP BY day '
                       'HAVING COUNT(*)>=? ORDER BY day DESC LIMIT 1',
                       (clock.astimezone(SHANGHAI).date().isoformat(), MIN_CASES)).fetchone()
    if day:
        close = datetime.fromisoformat(day[0] + 'T23:59:59.999999').replace(tzinfo=SHANGHAI)
        prior = summary(conn, close, include_reference)
        if prior['current'] is not None:
            result['last_complete'] = dict(prior, as_of=day[0])
    return result


def summary(conn, clock=None, include_reference=False):
    clock = clock or datetime.now(timezone.utc)
    today = clock.astimezone(SHANGHAI).date()
    key = today.isoformat()
    days = {}
    stamps = []
    archive_days = set()
    for day,name,cash,gross,cash_at,steam_at,source in conn.execute(
            'SELECT day,name,cash,gross,cash_at,steam_at,source FROM buff_case_asks '
            'WHERE day BETWEEN ? AND ? ORDER BY day,name', (today.replace(month=1,day=1).isoformat(),key)):
        if day == key:
            start, end = datetime.fromisoformat(cash_at), datetime.fromisoformat(steam_at)
            if max(start,end) > clock:
                continue
            stamps.append(start)
        if source == 'iflow':
            archive_days.add(day)
        days.setdefault(day,{})[name] = NET_DIVISOR * cash / gross
    current_cases = days.get(key,{})
    current = median(current_cases.values()) if len(current_cases) >= MIN_CASES else None
    # Each score is the historical cost minus today's cost on that day's shared cases.
    savings = {}
    if current is not None:
        for day, quotes in days.items():
            shared = quotes.keys() & current_cases.keys()
            if day < key and len(shared) >= MIN_CASES:
                savings[day] = round(median(quotes[n] for n in shared)
                                     - median(current_cases[n] for n in shared), 10)
    reference_days = set()
    gaps = []
    if include_reference and current is not None:
        reference = {}
        for day, name, cash, gross in conn.execute(
                'SELECT day,name,cash,gross FROM buff_daily_reference WHERE day>=? AND day<?',
                (today.replace(month=1, day=1).isoformat(), key)):
            reference.setdefault(day, {})[name] = NET_DIVISOR * cash / gross
        for day, quotes in reference.items():
            if day in savings:
                strict = days[day]
                shared = quotes.keys() & strict.keys() & current_cases.keys()
                if len(shared) >= MIN_CASES:
                    gaps.append(abs(median(quotes[n] for n in shared) - median(strict[n] for n in shared)))
                continue
            shared = quotes.keys() & current_cases.keys()
            if len(shared) >= MIN_CASES:
                savings[day] = round(median(quotes[n] for n in shared)
                                     - median(current_cases[n] for n in shared), 10)
                reference_days.add(day)
    periods = calendar_periods(today, 0 if current is not None else None, savings)
    for period in periods:
        values = [v for day,v in savings.items() if day >= period['start']]
        period['reference_days'] = sum(d >= period['start'] for d in reference_days)
        period['ties'] = values.count(0)
        period['saving'] = median(values) if values else None
        period['best'] = None  # A matched difference is not a historical index level.
        if current is None:
            period['reason'] = '等待今日至少两种高成交箱的 BUFF 和 Steam 挂单'
    return dict(current=current, members=list(current_cases), periods=periods,
                at=min(stamps).isoformat() if stamps else None, archive_days=len(archive_days),
                overlap=len(gaps), median_gap=median(gaps) if gaps else None)
