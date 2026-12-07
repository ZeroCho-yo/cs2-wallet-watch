function timingRank(p) {
  if (!Number.isInteger(p.valid) || p.valid <= 0 || !Number.isInteger(p.wins)
      || p.wins < 0 || p.wins > p.valid) return null;
  const tenths = Math.round(1000 * p.wins / p.valid);
  // Reserve 100% for a win against every recorded day.
  const percent = p.wins === p.valid ? 100 : Math.min(999, tenths) / 10;
  return {percent, stars:Math.floor(5 * p.wins / p.valid)};
}

function buffPeriodSignal(p, sourceGap) {
  if (!Number.isFinite(p.saving) || !p.valid) return '暂无比较';
  if (p.valid < 7) return '样本少';
  if (p.reference_days && !Number.isFinite(sourceGap)) return '待核实';
  const margin = Math.max(0.005, p.reference_days ? sourceGap : 0);
  if (Math.abs(p.saving) <= margin) return p.reference_days && Math.abs(p.saving)>0.005 ? '不明朗' : '接近平常';
  return p.saving > 0 ? '偏便宜' : '偏贵';
}

function buffVerdict(periods, sourceGap) {
  const signals = periods.filter(p => ['本月','本季'].includes(p.label)
    && p.valid >= 7 && Number.isFinite(p.percent)).map(p => buffPeriodSignal(p, sourceGap));
  const cheap = signals.includes('偏便宜'), dear = signals.includes('偏贵');
  if (cheap && !dear) return '今天适合倒余额';
  if (dear && !cheap) return '今天偏贵，建议等等';
  return signals.length ? '今天建议观望' : '数据不足，暂难判断';
}

function showTiming() {
  const usePublic=$('timing-source').value==='public';
  const archive=$('timing-source').value==='archive';
  const reference=$('timing-source').value==='buff';
  const buff=reference || $('timing-source').value==='buff-strict';
  const latest=reference ? data.market?.buff_reference : buff ? data.market?.buff_timing : archive ? data.market?.archive_timing : usePublic ? data.market?.public_timing : data.provider_history?.calendar_summary;
  const prior=buff && !Number.isFinite(latest?.current) ? latest?.last_complete : null;
  const summary=prior || latest;
  $('timing-title').textContent=prior ? '最近挂刀指数' : '当前挂刀指数';
  const current=summary?.current;
  $('timing-index').textContent=Number.isFinite(current)?current.toFixed(3):'—';
  const available=Number.isFinite(current);
  const dayOf=t=>new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Shanghai'}).format(new Date(t));
  const older=summary?.at && dayOf(summary.at)!==dayOf(Date.now());
  if(older) $('timing-title').textContent='最近挂刀指数';
  const periods=summary?.periods || [];
  $('timing-verdict').textContent=!available ? '报价未齐，暂难判断'
    : older ? dayOf(summary.at)+' · 等待今日报价' : prior ? prior.as_of+' · 等待今日报价' : buff ? buffVerdict(periods, summary.median_gap) : '历史折扣对照';
  $('timing-cost').textContent=available
    ? (buff ? 'BUFF 买入 → Steam 挂售' : $('timing-source').selectedOptions[0].textContent)
      +' · 每 100 余额约需 '+(100*current).toFixed(2)+' 现金' : '';
  const list=$('timing-periods');
  list.replaceChildren();
  for (const p of periods) {
    const rank=available ? timingRank(p) : null;
    const line=text('div','','timing-period');
    line.append(text('span',p.label),text('strong',rank ? '优于 '+rank.percent+'%' : p.days===0 ? '本期首日' : '暂无比较'));
    if (rank) {
      const stars=text('span','','timing-stars');
      stars.setAttribute('aria-label',rank.stars+' / 5 星');
      stars.append(text('b','★'.repeat(rank.stars)),text('i','☆'.repeat(5-rank.stars)));
      line.append(stars,text('small',p.valid+' 天'));
      line.title=(prior ? prior.as_of : '今天')+'比 '+p.valid+' 个可比日中的 '+p.wins+' 天便宜';
    }
    list.append(line);
  }
  const context=$('timing-context');
  const error=reference ? data.market?.buff_reference_error || data.market?.buff_error
    : buff ? data.market?.buff_error : archive ? data.market?.archive_error : usePublic ? data.market?.public_error : '';
  context.textContent=[summary?.at ? '报价时间 '+date(summary.at) : '', error].filter(Boolean).join(' · ');

}

// USD wallet estimate, in cents. Steam and CS2 fees each have a one-cent minimum.
function caseNetCents(gross) {
  if (!Number.isSafeInteger(gross) || gross < 3) return null;
  const total = net => net + Math.max(1, Math.floor(net/20)) + Math.max(1, Math.floor(net/10));
  let net = Math.min(gross-2, Math.floor(gross*100/115));
  while (total(net+1) <= gross) net++;
  while (total(net) > gross) net--;
  return net;
}

function caseComparison(item, volume, source, now) {
  const listing=item[source], book=item.steam;
  const age = at => now-Date.parse(at);
  const good = (at,minutes) => age(at)>=0 && age(at)<=minutes*60000;
  const cashOK = listing?.cents>0 && good(listing.at,720);
  const bookOK = book && good(book.at,15);
  const discount = price => {
    const net=caseNetCents(price);
    return cashOK && bookOK && net ? 10*listing.cents/net : null;
  };
  const status = !listing?.cents ? '缺买价' : !cashOK ? '买价已过期'
    : !bookOK ? '等待新盘口' : !book.ask && !book.bid ? '暂无挂单'
    : good(listing.at,15) ? '双边近 15 分钟' : '买价有延迟';
  return {item,listing,book,volume,status,ask:discount(book?.ask),bid:discount(book?.bid)};
}

function showCaseTable(market) {
  const names={'Revolution Case':'变革武器箱','Recoil Case':'反冲武器箱',
    'Dreams & Nightmares Case':'梦魇武器箱','Fracture Case':'裂空武器箱','Snakebite Case':'蛇噬武器箱',
    'Clutch Case':'命悬一线武器箱','Prisma Case':'棱彩武器箱','Prisma 2 Case':'棱彩 2 号武器箱',
    'Gallery Case':'画廊武器箱','Fever Case':'热潮武器箱'};
  const source=$('case-source').value, order=$('case-order').value, now=Date.parse(data.checked_at);
  const volumes=new Map((market.cases || []).map(v=>[v.name,v]));
  const rows=(market.case_live || []).map(item=>caseComparison(item,volumes.get(item.name),source,now));
  const sortValue=r=>order==='volume' ? -(r.volume?.volume ?? -1) : r[order] ?? Infinity;
  rows.sort((a,b)=>sortValue(a)-sortValue(b) || a.item.name.localeCompare(b.item.name));
  const body=$('public-cases'); body.replaceChildren();
  const usd=c=>Number.isFinite(c)?'$'+(c/100).toFixed(2):'—';
  const link=(name,url)=>{
    const a=text('a',name); a.href=url; a.target='_blank'; a.rel='noreferrer'; return a;
  };
  const sale=(gross,discount)=>{
    const cell=text('td',Number.isFinite(discount)?discount.toFixed(2)+' 折':'—');
    if (gross) cell.append(text('small',usd(gross)+' → '+usd(caseNetCents(gross))));
    return cell;
  };
  for (const row of rows) {
    const {item,listing,book,volume}=row, tr=text('tr',''), title=text('td',names[item.name] || item.name);
    const links=text('small','');
    links.append(link('BUFF','https://buff.163.com/goods/'+item.buff_id),document.createTextNode(' · '),
      link('Steam','https://steamcommunity.com/market/listings/730/'+encodeURIComponent(item.name)));
    if(source==='csfloat') links.append(document.createTextNode(' · '),link('CSFloat','https://csfloat.com/search?market_hash_name='+encodeURIComponent(item.name)));
    title.append(links);
    const vol=text('td',volume?.volume?.toLocaleString('zh-CN') ?? '—');
    if(volume?.at) vol.append(text('small','成交量记录 '+date(volume.at)));
    const seen=text('td',row.status);
    if(listing?.at) seen.append(text('small','买价 '+date(listing.at)));
    if(book?.at) seen.append(text('small','盘口 '+date(book.at)));
    tr.append(title,text('td',usd(listing?.cents)),sale(book?.ask,row.ask),sale(book?.bid,row.bid),vol,seen);
    body.append(tr);
  }
  const quoted=rows.filter(r=>r.ask!==null || r.bid!==null).length;
  $('public-case-status').textContent='可比 '+quoted+'/'+rows.length+' 种 · 美元报价，折数越低越划算 · '
    +(source==='buff'?'BUFF 买价取自 CSGO Trader 最新公开文件':'CSFloat 买价取自平台最低挂牌快照')
    +' · '+(market.enabled?'云端每两小时检查':'自动采集已暂停')+(market.case_live_error?' · '+market.case_live_error:'')
    +(market.steam_error?' · 成交量更新：'+market.steam_error:'');
}

