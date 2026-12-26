import queries from './queries.js';
import { AsyncChdb, selectBundle } from './vendor/index.js';
const $ = (id) => document.getElementById(id);
const url = new URL(location.href);
let language = url.searchParams.get("lang");
if (!["en", "zh"].includes(language)) {
  try { language = localStorage.getItem("stocksLanguage"); } catch {}
}
const zh = language === "zh";
const tr = (english, chinese) => zh ? chinese : english;
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
const number = (x) => x.toLocaleString("en-US");
const size = (x) =>
  x >= 1048576
    ? (x / 1048576).toFixed(2) + " MiB"
    : (x / 1024).toFixed(1) + " KiB";
function highlight(el, s) {
  el.innerHTML = s
    .split(/('[^']*'|\b\w+\b)/g)
    .map((w) => {
      const tag =
        /^(SELECT|AS|GROUP|BY|LIMIT|HAVING|ON|AND|ORDER|WHERE|WITH|FROM|JOIN|INNER|DESC|ASC|OVER|PARTITION|LEFT|UNION|ALL|FILTER|CREATE|VIEW|OR|REPLACE|DATE|BETWEEN|import|print)$/i.test(
          w,
        )
          ? "b"
          : /^['0-9]/.test(w)
            ? "i"
            : /^(count|year|max|min|avg|round|sum|read_parquet|lag|date_trunc|date_part|quantile_cont|cast)$/i.test(
                  w,
                )
              ? "em"
              : "";
      return tag ? `<${tag}>${esc(w)}</${tag}>` : esc(w);
    })
    .join("");
}
const questions = [
  [
    tr("How much did one IBM share cost?", "当年买一股 IBM 要多少钱？"),
    tr("IBM traded at $364.75 on January 2, 1970. Weeks start on Monday, so the first row is dated December 29, 1969. Try INTC.", "1970 年 1 月 2 日的记录是 364.75 美元。按周一分组，第一行会落到 1969 年 12 月 29 日。试试把 IBM 换成 INTC。"),
  ],
  [
    tr("Which stocks have over 5,000 daily records?", "哪些股票留下了五千条以上的日线？"),
    tr("Rank symbols by record count alongside their historical names. The first date marks the start of coverage.", "按记录数排列，附上当时的公司名。第一条记录只能说明数据从哪天开始覆盖。"),
  ],
  [
    tr("Which stocks fell the most on October 19, 1987?", "1987 年 10 月 19 日，哪些股票跌得最狠？"),
    tr("Compare Black Monday with the previous recorded close. Exclude prior prices of $1 or less.", "逐只比较黑色星期一与上一个有记录交易日的收盘价，过滤前收盘价不超过 1 美元的股票。"),
  ],
  [
    tr("Which listings share the same markets?", "各个挂牌市场组合有多少只股票？"),
    tr("Group each symbol by its set of markets and count the symbols in each group.", "把同一代码的挂牌市场排成一组，再数每种组合有多少只股票。"),
  ],
  [
    tr("How did volume change during the day?", "一天之内，成交量怎样变化？"),
    tr("Subtract consecutive cumulative values to estimate interval volume. The first row has no previous value. Choose a date in 2008–2011.", "用前后两次累计成交量的差估算区间成交量。第一条缺少前值。可选 2008–2011 年。"),
  ],
  [
    tr("How many quotes did companies get each year?", "一年收到的报价有多少？"),
    tr("Compare the mean and median and count companies with fewer than 100 quotes per year.", "看均值与中位数的距离，再数一年不足 100 条报价的公司。"),
  ],
  [
    tr("Which hour has the most quotes?", "一天里，哪个小时报价最密集？"),
    tr("Count quotes by hour using source timestamps. A quote need not lead to a trade.", "按源文件时间分小时计数，一条报价不一定对应一笔成交。"),
  ],
  [
    tr("Do the quote counts match the source catalog?", "原始目录和文件里的报价数相符吗？"),
    tr("Check annual totals against actual intraday rows and compare the date ranges of both price tables.", "比较年度清单承诺的报价数与实际日内行数，并查看两种行情的日期范围。"),
  ],
  [
    tr("Which stocks have the most daily records?", "哪些股票的日线最完整？"),
    tr("Compare average price, peak high and total volume for the top 100 by row count.", "按日线条数取前 100 名，一起看均价、最高价和累计成交量。"),
  ],
  [
    tr("How did daily coverage and mean prices change by year?", "各年的日线记录数和均价如何变化？"),
    tr("Each row has equal weight. Stock splits and changes in the mix of stocks affect the mean.", "按记录等权计算。股票构成与拆股都会影响均价。"),
  ],
  [tr("Which symbols have the most intraday quotes?", "哪些代码的日内报价最多？"), tr("Compare mean and maximum prices for the top 100 by quote count.", "按报价条数取前 100 名，比较均价和最高报价。")],
  [
    tr("How many quotes exceeded one cent?", "高于一美分的报价有多少？"),
    tr("The raw volume sum counts cumulative values repeatedly. Do not use it as total traded volume.", "同时展示原始 volume 字段的和。累计值直接相加会重复计算，不能当成总成交量。"),
  ],
  [tr("How wide is the bid–ask spread?", "买卖报价之间相差多少？"), tr("Average the spread only when both prices are positive.", "只对买价、卖价均为正的记录计算平均价差。")],
  [
    tr("How many daily and intraday pairs share a symbol?", "同一代码的日线和日内报价能配成多少对？"),
    tr("Join stress test. Match by symbol across all dates and rank the top 20 by pair count. Use a desktop browser.", "关联压力测试。仅按代码连接，忽略日期，取配对最多的 20 个代码。建议用桌面浏览器运行。"),
  ],
];
document.documentElement.lang=zh?'zh-CN':'en';
$('lang').textContent=tr('中文','English');
$('lang').onclick=()=>{
 const next=tr('zh','en');try{localStorage.setItem('stocksLanguage',next)}catch{}
 location.search='?lang='+next;
};
$('compare').href='https://alitrack.github.io/stocks-vortex-demo/compare.html?lang='+tr('en','zh');
$('compare').textContent=tr('Compare','横向对比');
$('intro').textContent=tr('43,360,773 rows · 14 queries · single-threaded ClickHouse in your browser. First run loads a 158 MB engine. Large scans need up to 370 MB of data. Use a desktop with Memory64 support. Prices in USD. Intraday files use Parquet V1 for compatibility.','4,336 万行 · 14 条查询 · 浏览器单线程 ClickHouse。首次运行加载 158 MB 引擎，全表扫描最多需要 370 MB 行情数据。建议使用支持 Memory64 的桌面浏览器。价格单位为美元。日内分片使用 Parquet V1 以兼容当前版本。');
const status=$('status'), loaded=new Set(), SMALL=['stocks_symbols','stocks_listings','stocks_intraday_symbols'];
let db, STATS;
try {
 const r=await fetch('stats.json');if(!r.ok)throw Error(r.status);STATS=await r.json();
 status.textContent=tr('Ready · load on first run','就绪 · 首次运行时加载');
} catch(e){status.textContent=tr('Manifest failed ','清单加载失败 ')+e;throw e}
const files=STATS.files;
const assets = { ...files };
for (const [name, meta] of Object.entries(files)) {
  meta.row_groups.forEach((g, i) => {
    if (g.point) assets[`${name}_${i}`] = { ...g.point, pointFile: true };
  });
}
// ---------- file resolution ----------
function chunkOf(ch) {
  return ch <= "G" ? "A_to_G" : ch <= "P" ? "H_to_P" : "Q_to_Z";
}

function filesFor(card, params) {
  const dailyAll = Object.keys(STATS.files)
    .filter((k) => k.startsWith("daily_"))
    .sort();
  const intraAll = Object.keys(STATS.files)
    .filter((k) => k.startsWith("intraday_"))
    .sort();
  switch (card.files) {
    case "none":
      return [];
    case "daily_all":
      return dailyAll;
    case "intraday_all":
      return intraAll;
    case "both_all":
      return dailyAll.concat(intraAll);
    case "daily_sym": {
      const s = (params.symbol || "").toUpperCase();
      return s ? ["daily_" + s[0]] : [];
    }
    case "intraday_symdate": {
      const s = (params.symbol || "").toUpperCase();
      const d = params.date || "";
      if (!s || !/^\d{4}-\d{2}-\d{2}$/.test(d)) return [];
      return ["intraday_" + d.slice(0, 4) + "_" + chunkOf(s[0])];
    }
  }
  return [];
}

function estimateFor(card, params) {
  const raw = filesFor(card, params);
  const names = raw.filter((n) => STATS.files[n]);
  const missing = raw.filter((n) => !STATS.files[n]);
  if (missing.length) {
    return {
      text: `⚠ ${tr("Missing shard", "无对应数据文件")}：${missing.join(", ")}${tr(" (check symbol and year)", "（该 symbol/年份组合可能无数据）")}`,
      names: [],
      need: [],
      bytes: 0,
      missing,
    };
  }
  let extra = "";
  if ((card.id === "q01" || card.id === "q05") && names.length === 1) {
    const parent = names[0];
    const symbol = params.symbol.toUpperCase();
    const groups = files[parent].row_groups;
    const hits = groups.flatMap((g, i) =>
      symbol >= g.sym_min && symbol <= g.sym_max &&
      (!params.date || !g.time_min || !g.time_max ||
        (params.date >= g.time_min.slice(0, 10) && params.date <= g.time_max.slice(0, 10)))
        ? [`${parent}_${i}`] : [],
    );
    if (!loaded.has(parent) && hits.length && hits.every(k => assets[k]?.pointFile)) {
      names.splice(0, 1, ...hits);
      extra = ` · ${hits.length}/${groups.length} ${tr("row groups · selected columns", "行组 · 仅查询所需列")}`;
    }
  }
  for (const small of SMALL) {
    if (card.sql.split(/\W+/).includes(small)) names.push(small);
  }
  const bytes = names.reduce((n, k) => n + assets[k].bytes, 0);
  const need = names.filter(k => !loaded.has(k));
  const pending = need.reduce((n, k) => n + assets[k].bytes, 0);
  return {
    text: `${names.length} ${tr("files", "个文件")} · ${size(bytes)}${extra} · ` +
      (need.length ? `${tr("Download up to", "最多下载")} ${size(pending)}` : tr("in memory", "已在内存")),
    names, need, bytes, missing: [],
  };
}

async function fetchBuf(name) {
  const { bytes, sha256, pointFile } = assets[name];
  const path = `${pointFile ? "points" : "data"}/${name}.parquet`;
  const verify = sha256 && globalThis.crypto?.subtle;
  if(!verify) throw Error(tr("Use HTTPS or localhost", "请使用 HTTPS 或 localhost"));
  const key = `${path}?v=${sha256}`;
  let cache;
  async function checked(response) {
    const buf = new Uint8Array(await response.arrayBuffer());
    if (buf.length !== bytes) throw Error(`${path} ${tr("size mismatch", "长度不符")}`);
    if (verify) {
      const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", buf));
      const hex = Array.from(hash, x => x.toString(16).padStart(2, "0")).join("");
      if (hex !== sha256) throw Error(`${path} ${tr("checksum mismatch. Reload the page.", "校验失败，请刷新页面")}`);
    }
    return buf;
  }
  if (verify && globalThis.isSecureContext) {
    try {
      cache = await caches.open(`stocks-v2:${new URL(".", location.href).pathname}`);
      const hit = await cache.match(key);
      if (hit) return await checked(hit);
    } catch (error) {
      console.warn(tr("Cache unavailable. Downloading again.", "本地缓存不可用，重新下载"), error);
    }
  }
  const response = await fetch(sha256 ? key : path);
  if (!response.ok) throw Error(`${path} HTTP ${response.status}`);
  const buf = await checked(response);
  if (cache) {
    try {
      await cache.put(key, new Response(buf));
    } catch (error) {
      console.warn(tr("Cannot persist cache. Using memory only.", "本地缓存写入失败，仅使用内存"), error);
    }
  }
  return buf;
}


async function prepare(names){
 if(!db){
  const bundle=selectBundle({baseUrl:new URL('./vendor',location.href).href,threads:'st'});
  if(!bundle.supported)throw Error(bundle.reasons.join(', '));
  status.textContent=tr('Loading chDB…','正在加载 chDB…');
  db=await AsyncChdb.create({moduleUrl:bundle.moduleUrl,wasmUrl:bundle.wasmUrl});
 }
 for(const name of names){
  if(loaded.has(name))continue;
  status.textContent=tr('Loading ','加载 ')+name;
  await db.putFile('/'+name+'.parquet',await fetchBuf(name));loaded.add(name);
 }
}
function bind(names,sql){
 const groups=new Map();
 for(const name of names){
  const table=name.startsWith('stocks_')?name:'stocks_'+name.split('_')[0];
  if(!groups.has(table))groups.set(table,[]);
  groups.get(table).push(`SELECT * FROM file('/${name}.parquet','Parquet')`);
 }
 return 'WITH '+Array.from(groups,([k,v])=>`${k} AS (${v.join(' UNION ALL ')})`).join(',\n')+'\n'+sql;
}
function display(out,card,text,isDefault,elapsed){
 const [heads,...rows]=text.trimEnd().split('\n').map(s=>JSON.parse(s));
 const count=rows.length;
 if(card.id==='a4' && (count!==1 || String(rows[0][0])!=='23892137' || String(rows[0][1])!=='28454305439907'))
  throw Error(tr('A4 volume validation failed','A4 成交量校验失败'));
 const match=!isDefault?tr('Custom inputs','自选参数'):count===card.expectRows?tr('Row count matches','行数与基准一致'):tr('Unexpected row count','行数异常');
 const cell=x=>x==null?'':String(x);
 const row=(a,tag)=>'<tr>'+a.map(x=>`<${tag}>${esc(cell(x))}</${tag}>`).join('')+'</tr>';
 out.innerHTML=`<div>${match} · ${number(count)} ${tr('rows','行')} · ${elapsed} ms</div><button>CSV ↓</button><div class="scroll"><table><thead>${row(heads,'th')}</thead><tbody>${rows.map(r=>row(r,'td')).join('')}</tbody></table></div>`;
 out.querySelector('button').onclick=()=>{
  const csv=[heads,...rows].map(r=>r.map(x=>'"'+cell(x).replaceAll('"','""')+'"').join(',')).join('\n');
  const a=document.createElement('a');a.download=card.id+'.csv';a.href=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),10000);
 };
}
const updates=[];
queries.forEach((card,i)=>{
 const section=document.createElement('section'),id=card.id;section.id=id;
 $('links').insertAdjacentHTML('beforeend',`<a href="#${id}">${id.toUpperCase()}</a>`);
 section.innerHTML=`<h3>${id.toUpperCase()} · ${questions[i][0]}</h3><p>${questions[i][1]}</p><div class="params"></div><pre></pre><div class="line"><button class="run">${tr('Run','运行')}</button><span class="est"></span></div><div class="result" role="status"></div>`;
 $('cards').append(section);
 const get=s=>section.querySelector(s),out=get('.result');
 for(const [key,spec] of Object.entries(card.params)){
  get('.params').insertAdjacentHTML('beforeend',`<label>${key} <input name="${key}" value="${spec.default}"></label>`);
 }
 function update(){
  let sql=card.sql, standard=true;const params={};
  for(const [k,spec] of Object.entries(card.params)){
   const v=get(`[name=${k}]`).value.trim().toUpperCase();
   if(!new RegExp('^'+spec.pattern+'$').test(v)){
    get('.est').textContent=tr('Check inputs','请检查参数');get('pre').textContent='';return;
   }
   params[k]=v;standard&&=v===spec.default;sql=sql.replaceAll('@@'+k+'@@',`'${v}'`);
  }
  highlight(get('pre'),sql);
  const est=estimateFor(card,params);get('.est').textContent=est.text;
  if(!est.missing.length)return {sql,standard,names:est.names};
 }
 section.oninput=()=>{out.replaceChildren();update()};updates.push(update);update();
 get('.run').onclick=async()=>{
  const plan=update();if(!plan)return;
  const controls=document.querySelectorAll('button.run,input');controls.forEach(x=>x.disabled=true);
  out.textContent=tr('Working…','正在运行…');const start=performance.now();
  try{
   await prepare(plan.names);status.textContent=tr('Running ','执行 ')+id;
   const result=await db.query(bind(plan.names,plan.sql),'JSONCompactEachRowWithNames');
   display(out,card,result.text(),plan.standard,Math.round(performance.now()-start));status.textContent=tr('Ready','就绪');
  }catch(e){out.textContent=String(e);status.textContent=tr('Query failed','查询失败');console.warn(String(e))}
  finally{controls.forEach(x=>x.disabled=false);updates.forEach(f=>f())}
 };
});
$(location.hash.slice(1))?.scrollIntoView();
