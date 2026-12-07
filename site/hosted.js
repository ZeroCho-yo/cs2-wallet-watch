const $ = id => document.getElementById(id);
const date = stamp => new Date(stamp).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',hour12:false});
const cash = cents => cents == null ? '—' : '¥'+(cents/100).toFixed(2);
const text = (tag,value,cls) => {
  const node=document.createElement(tag);
  node.textContent=value;
  if(cls) node.className=cls;
  return node;
};
let data;
async function refresh() {
  try {
    const response=await fetch('./market.json',{cache:'no-store'});
    if(!response.ok) throw new Error();
    data=await response.json();
    $('sync-time').textContent='云端检查 '+date(data.checked_at)+'（北京时间）';
    showTiming();
    showCaseTable(data.market);
  } catch {
    $('timing-title').textContent='上次读取的指数';
    $('timing-verdict').textContent='连接中断，等待重连';
    $('public-case-status').textContent='连接中断，等待重连';
  } finally {
    setTimeout(refresh,60000);
  }
}
$('timing-source').onchange=()=>{if(data)showTiming();};
for(const id of ['case-source','case-order']) $(id).onchange=()=>{if(data)showCaseTable(data.market);};
refresh();
