(() => {
  const $ = id => document.getElementById(id);
  const page = document.body.dataset.page;
  const params = new URLSearchParams(location.search);
  const filters = ['q','label','source','topic','kind','from','to','sort'];
  const root = document.documentElement;
  const token = document.querySelector('meta[name="marketpulse-token"]').content;
  const labels = ['positive','negative','neutral'];
  const colors = {positive:'up',negative:'down',neutral:'neutral'};
  const defaults = {company:'reliance',period:'6m',mode:'demo'};
  const state = {...defaults, page:1, peer:'', horizon:5};
  for (const key of [...Object.keys(defaults), ...filters, 'peer']) {
    if (params.has(key)) state[key] = params.get(key);
  }
  if (params.has('horizon') && [1,5,10].includes(Number(params.get('horizon')))) state.horizon = Number(params.get('horizon'));
  if (Number(params.get('page')) > 1) state.page = Number(params.get('page'));
  const read = (key, fallback) => {
    try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
  };
  const save = (key, value) => { try { localStorage.setItem(key,value); } catch {} };
  let watchlist = read('marketpulse-watchlist',[]);
  if (!Array.isArray(watchlist)) watchlist=[];
  const companyNames = Object.fromEntries(Array.from($('company')?.options ?? []).map(option=>[option.value,option.textContent]));
  const knownNames = read('marketpulse-companies',companyNames);
  if (Object.keys(companyNames).length) save('marketpulse-companies',JSON.stringify(companyNames));
  let data, model, candle = 'candle', loadId = 0, forecastTimer, runId = 0;
  const money = new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR',maximumFractionDigits:2});
  const compact = new Intl.NumberFormat('en-IN',{notation:'compact',maximumFractionDigits:1});
  const num = (value, places=2) => value === null || value === undefined ? '—' : Number(value).toFixed(places);
  const pct = (value, places=2) => value === null || value === undefined ? '—' : num(value*100,places)+'%';
  const round = value => value == null ? '—' : money.format(value);
  const signed = value => value == null ? '—' : (value>0?'+':'')+num(value);
  const direction = value => value > 0 ? 'up' : value < 0 ? 'down' : 'neutral';
  const date = (value, withTime=false) => value ? new Intl.DateTimeFormat('en-IN',{
    timeZone:'Asia/Kolkata',day:'2-digit',month:'short',year:'numeric',
    ...(withTime ? {hour:'2-digit',minute:'2-digit',hour12:false} : {})
  }).format(new Date(value.length===10 ? value+'T00:00:00+05:30' : value)) : '—';
  const text = (id,value) => { const host = $(id); if (host) host.textContent=value; };
  const make = (tag, value='', kind='') => {
    const element=document.createElement(tag);
    if (kind) element.className=kind;
    element.textContent=value;
    return element;
  };
  function fill(id, elements) {
    const host=$(id);
    if (host) host.replaceChildren(...elements);
  }
  function cap(value) { return value ? value[0].toUpperCase()+value.slice(1) : ''; }
  function badge(label) { return make('span',label ? cap(label) : 'Awaiting score','badge '+(colors[label] || 'neutral')); }
  function notice(message='', error=false) {
    const node=$('notice');
    if (!node) return;
    node.hidden=!message;
    node.textContent=message;
    node.classList.toggle('error',error);
  }
  function query(extra={}) {
    return new URLSearchParams(Object.entries({...state,...extra}).filter(([,value])=>value!=='' && value!==undefined)).toString();
  }
  function context(extra={}) {
    return new URLSearchParams({...Object.fromEntries(Object.keys(defaults).map(key=>[key,state[key]])),...extra}).toString();
  }
  async function api(path,{method='GET',body,extra}={}) {
    const headers = method === 'POST' ? {'X-MarketPulse':token} : {};
    if (typeof body === 'string') headers['Content-Type']='application/json';
    const response=await fetch('/api/'+path+'?'+query(extra),{method,headers,body});
    const payload=await response.json();
    if (!response.ok) throw new Error(payload.error || 'Request failed.');
    return payload;
  }
  function updateNav() {
    document.querySelectorAll('a.nav-link,a.nav-link-context,a.brand').forEach(link=>{
      link.href=link.pathname+'?'+context();
    });
    $('top-mode').classList.toggle('real',state.mode==='real');
    $('top-mode').replaceChildren(make('i'),document.createTextNode(state.mode==='demo' ? 'Demo data' : 'Historical data'));
  }
  function renderWatch() {
    const host=$('watchlist');
    const names={...knownNames,...companyNames};
    const entries=watchlist.filter(key=>names[key]);
    host.replaceChildren(...(entries.length ? entries.map(key=>{
      const link=make('a',names[key],'watch-item');
      link.href='/overview?'+context({company:key});
      return link;
    }) : [make('small','Star a company to track it.')]));
    const star=$('watch-toggle');
    if (star) {
      const selected=watchlist.includes(state.company);
      star.setAttribute('aria-pressed',String(selected));
      star.title=selected?'Remove from watchlist':'Add to watchlist';
      star.setAttribute('aria-label',star.title);
    }
  }
  function syncControls() {
    for (const id of ['company','mode','horizon','peer',...filters]) {
      const control=$(id);
      if (control && id!=='source' && id!=='topic') control.value=state[id] ?? '';
    }
    if ($('peer')) Array.from($('peer').options).forEach(option=>{option.disabled=option.value===state.company;});
    document.querySelectorAll('[data-period]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.period===state.period)));
    document.querySelectorAll('.historical').forEach(node=>{node.hidden=state.mode!=='real';});
    const name=companyNames[state.company] || '';
    text('company-symbol',name.split(' ').slice(0,2).map(word=>word[0]).join('').toUpperCase());
    updateNav();
    renderWatch();
  }
  function syncExports() {
    document.querySelectorAll('a[href^="/api/export/"]').forEach(link=>{link.href=link.pathname+'?'+query();});
  }
  function stat(label,value,description,kind='') {
    const node=make('div','','kpi'), caption=make('span',label,'kpi-label');
    caption.prepend(make('i'));
    const hint=make('small',description);
    hint.title=description;
    node.append(caption,make('strong',value,kind),hint);
    return node;
  }
  function headerData(payload) {
    const {latest,metadata,coverage}=payload;
    text('ticker','NSE: '+metadata.ticker.replace(/\.NS$/,''));
    const source=state.mode==='demo' ? 'Synthetic prices and headlines' : latest.date ?
      'Yahoo Finance · EOD · cached '+date(metadata.update,true)+' IST' : 'No cached history · refresh to download';
    text('source-value',source);
    text('coverage',coverage.length ? 'Text coverage '+date(coverage[0])+' – '+date(coverage[1])+' (IST)' : 'No text in selected window');
    text('play-model',metadata.model);
    if ($('pending')) text('pending',metadata.pending ? metadata.pending+' documents await FinBERT scoring.' : 'Import a CSV or configure publisher feeds and X in .env.');
  }
  function headline(row) {
    const host=make('div','','headline-row'), main=make('div');
    const title=row.url ? make('a',row.headline) : make('strong',row.headline);
    if (row.url) {title.href=row.url;title.target='_blank';title.rel='noopener noreferrer';}
    main.append(title,make('small',row.source+' · '+date(row.published)));
    host.append(main,badge(row.label));
    return host;
  }
  function headlines(id,rows) {
    fill(id,rows.length ? rows.map(headline) : [make('p','No scored headlines in this window.','empty')]);
  }
  function renderData(payload) {
    headerData(payload);
    const {market,latest,distribution,average}=payload;
    const total=labels.reduce((sum,key)=>sum+distribution[key],0);
    const tone=average==null ? 'No scored documents' : total+' scored documents';
    if (page==='overview') {
      fill('kpis',[
        stat('Latest close',round(latest.close),latest.date ? date(latest.date)+' · EOD' : 'Awaiting historical prices'),
        stat('Daily change',latest.return==null ? '—' : (latest.return>0?'+':'')+pct(latest.return),'Vs. previous close',direction(latest.return)),
        stat('Trading volume',latest.volume==null ? '—' : compact.format(latest.volume),'Shares traded'),
        stat('Volatility',pct(latest.volatility,1),'20-session annualized'),
        stat('Sentiment score',signed(average),tone,direction(average))
      ]);
      fill('distribution',labels.map(label=>{
        const item=make('div'), name=make('span',cap(label),'label-name');
        name.prepend(make('i','','dot '+colors[label]));
        item.append(name,make('strong',total ? pct(distribution[label]/total,1) : '—'));
        return item;
      }));
      headlines('recent',payload.recent);
    }
    if (page==='sentiment') {
      fill('kpis',[
        stat('Mean sentiment',signed(average),tone,direction(average)),stat('Scored documents',String(total),payload.metadata.model),
        ...labels.map(label=>stat(cap(label),total?pct(distribution[label]/total,1):'—',distribution[label]+' documents',colors[label])),
      ]);
      fill('keywords',payload.keywords.length ? payload.keywords.map(word=>make('span',word,'chip')) :
        [make('p','More scored text is needed to derive terms.','empty')]);
      fill('source-counts',Object.entries(payload.source_counts).sort((a,b)=>b[1]-a[1]).map(([name,count])=>make('span',name+' · '+count,'chip')));
      headlines('positive-headlines',payload.tone_headlines.positive);
      headlines('negative-headlines',payload.tone_headlines.negative);
    }
    fill('insights',payload.insights.length ? payload.insights.map(item=>make('li',item)) :
      [make('li','Download historical prices to calculate observations.')]);
    if (page==='news') renderNews(payload);
    if (page==='drivers') $('peer-section').hidden=!state.peer;
    if (!market.length && state.mode==='real' && page!=='news') {
      notice('No historical prices are cached for this company. Refresh from Market Overview.');
    }
  }
  function renderCharts() {
    if (!data || typeof charts==='undefined') return;
    if (page==='overview') { charts.price(data.market,candle); charts.donut(data.distribution); }
    if (page==='sentiment') charts.sentiment(data);
    if (page==='drivers') charts.drivers(data,state,[data.metadata.name,companyNames[state.peer]]);
    if (model) charts.models(model,data.market,state.horizon,$('scenario')?.value || 'SARIMAX');
  }
  function table(headers,rows) {
    if (!rows.length) return make('div','No results for this selection.','empty');
    const host=make('table'), header=host.createTHead().insertRow();
    headers.forEach(value=>{const cell=make('th',value);cell.scope='col';header.append(cell);});
    const body=host.createTBody();
    for (const row of rows) {
      const tr=body.insertRow();
      for (const value of row) {
        const cell=tr.insertCell();
        if (value instanceof Node) cell.append(value); else cell.textContent=value;
      }
    }
    return host;
  }
  function renderNews(payload) {
    for (const [key,options] of [['source',payload.sources],['topic',payload.topic_options]]) {
      const control=$(key);
      control.replaceChildren(new Option('All '+(key==='source'?'sources':'topics'),''),
        ...options.map(value=>new Option(value,value)));
      if (options.includes(state[key])) control.value=state[key];
    }
    text('news-total',payload.count+' matching documents · timestamps in IST');
    text('page-index','Page '+payload.page+' of '+payload.total_pages);
    state.page=payload.page;
    $('prev').disabled=payload.page<=1;
    $('next').disabled=payload.page>=payload.total_pages;
    fill('news-table',[table(['Headline','Source / Type','Published','Sentiment','Score','Topic'],payload.news.map(row=>{
      const content=make('div'), title=row.url ? make('a',row.headline,'article-link') : make('strong',row.headline);
      if (row.url) { title.href=row.url; title.target='_blank'; title.rel='noopener noreferrer'; }
      content.append(title);
      if (row.text && row.text!==row.headline) {
        const details=make('details');
        details.append(make('summary','Read text'),make('p',row.text));
        content.append(details);
      }
      const tone=make('div');
      tone.append(badge(row.label));
      if (row.label) tone.append(make('small',labels.map(key=>cap(key)+' '+pct(row[key],0)).join(' · ')));
      return [content,row.source+' / '+(row.kind==='x'?'Social':'News'),date(row.published,true),tone,signed(row.score),row.topic || '—'];
    }))]);
  }
  function renderModels(result) {
    model=result;
    $('model-empty').hidden=Boolean(result);
    $('model-results').hidden=!result;
    if (!result) return;
    if ($('scenario')) $('scenario').disabled=!result.forecasts.SARIMAX;
    const current=result.metrics.filter(row=>row.horizon===state.horizon);
    const arima=current.find(row=>row.model==='ARIMA'), baseline=current.find(row=>row.model==='Naive');
    const sarimax=current.find(row=>row.model==='SARIMAX');
    let comparison=result.note;
    if (sarimax) {
      const delta=sarimax.rmse-arima.rmse, naiveDelta=sarimax.rmse-baseline.rmse;
      const message=value=>Math.abs(value)<.005 ? 'matched the RMSE of' : 'had '+money.format(Math.abs(value))+(value<0?' lower':' higher')+' RMSE than';
      comparison='At '+state.horizon+' sessions, SARIMAX '+message(delta)+' ARIMA and '+message(naiveDelta)+' the naive baseline ('+sarimax.n+' forecast origins).';
      if (state.mode==='demo') comparison+=' This is a synthetic benchmark with a planted sentiment–return relationship.';
    }
    text('research-result',comparison);
    const control=result.ablation.find(row=>row.horizon===state.horizon);
    if ($('ablation')) {
      text('ablation',control ? 'Matched order without sentiment: '+money.format(control.rmse)+
        ' RMSE vs. '+money.format(sarimax.rmse)+' with sentiment at '+state.horizon+' sessions.' :
        'A same-order sentiment ablation is unavailable for this training window.');
    }
    fill('metrics',[table(['Model','Horizon','MAE (₹)','RMSE (₹)','MAPE','Direction','Origins'],
      result.metrics.map(row=>[row.model,row.horizon+' sessions',num(row.mae),num(row.rmse),num(row.mape)+'%',num(row.direction,1)+'%',row.n]))]);
    const diagnostics=Object.entries(result.diagnostics).map(([name,values])=>[
      name,result.orders[name]?.join(', ') || '—',num(values.ljung_box_p,4),num(values.jarque_bera_p,4)
    ]);
    fill('model-details',[make('p','Estimated on '+date(result.training_start)+' – '+date(result.training_end)+' · ADF p = '+num(result.adf_p,4)),
      table(['Model','(p, d, q)','Ljung–Box p','Jarque–Bera p'],diagnostics)]);
    renderCharts();
  }
  async function loadModels(start=false) {
    if (!$('model-empty')) return;
    clearTimeout(forecastTimer);
    const id=++runId;
    if (start) $('train').disabled=true;
    try {
      const {result,job}=await api('forecast',{method:start?'POST':'GET'});
      if (id!==runId) return;
      $('train').disabled=job.state==='running';
      text('job-status',job.message || (result?'Stored run':'Ready'));
      renderModels(result);
      if (job.state==='running') forecastTimer=setTimeout(loadModels,850);
    } catch (error) {
      if (id!==runId) return;
      $('train').disabled=false;
      text('job-status',error.message);
    }
  }
  async function load({quiet=false}={}) {
    const id=++loadId;
    clearTimeout(forecastTimer);
    runId++;
    model=null;
    if ($('model-empty')) renderModels(null);
    syncControls();
    syncExports();
    history.replaceState(null,'',location.pathname+'?'+query());
    if (!quiet) {
      notice();
      $('loading').hidden=false;
      $('page-body').hidden=true;
    }
    try {
      const payload=await api('data');
      if (id!==loadId) return;
      data=payload;
      $('loading').hidden=true;
      $('page-body').hidden=false;
      renderData(payload);
      renderCharts();
      await loadModels();
    } catch (error) {
      if (id!==loadId) return;
      notice(error.message,true);
      $('loading').hidden=true;
    }
  }
  const delay = milliseconds => new Promise(resolve=>setTimeout(resolve,milliseconds));
  async function provider(action,button) {
    button.disabled=true;
    const company=state.company;
    try {
      let {job}=await api(action,{method:'POST'});
      while (job.state==='running' && company===state.company && state.mode==='real') {
        notice(job.message);
        await delay(950);
        if (company!==state.company || state.mode!=='real') return;
        job=(await api('status'))[action];
      }
      if (company!==state.company || state.mode!=='real') return;
      await load({quiet:true});
      notice(job.message,job.state==='error');
    } catch (error) { notice(error.message,true); }
    finally { button.disabled=false; }
  }
  $('theme').addEventListener('click',()=>{
    root.dataset.theme=root.dataset.theme==='dark'?'light':'dark';
    save('marketpulse-theme',root.dataset.theme);
    renderCharts();
  });
  $('nav-toggle').addEventListener('click',()=>{
    const sidebar=$('sidebar'), mobile=matchMedia('(max-width:790px)').matches;
    if (mobile) {
      const opened=sidebar.classList.toggle('open');
      $('nav-toggle').setAttribute('aria-expanded',String(opened));
      if (opened) sidebar.querySelector('.nav-link').focus();
    } else {
      root.dataset.sidebar=root.dataset.sidebar==='collapsed'?'expanded':'collapsed';
      $('nav-toggle').setAttribute('aria-expanded',String(root.dataset.sidebar==='expanded'));
      save('marketpulse-sidebar',root.dataset.sidebar);
      requestAnimationFrame(()=>window.dispatchEvent(new Event('resize')));
    }
  });
  const closeMobile=()=>{
    $('sidebar').classList.remove('open');
    $('nav-toggle').setAttribute('aria-expanded','false');
  };
  document.addEventListener('keydown',event=>{
    if (event.key==='Escape' && $('sidebar').classList.contains('open')) { closeMobile(); $('nav-toggle').focus(); }
  });
  document.addEventListener('click',event=>{
    if ($('sidebar').classList.contains('open') && !event.target.closest('#sidebar,#nav-toggle')) closeMobile();
  });
  $('nav-toggle').setAttribute('aria-expanded',String(!matchMedia('(max-width:790px)').matches && root.dataset.sidebar!=='collapsed'));
  if (!$('company')) { updateNav(); renderWatch(); return; }
  if (!(state.company in companyNames)) state.company=defaults.company;
  if (!['demo','real'].includes(state.mode)) state.mode=defaults.mode;
  if (!Array.from(document.querySelectorAll('[data-period]')).some(button=>button.dataset.period===state.period)) state.period=defaults.period;
  const resetFilters=()=>{for (const key of filters) delete state[key];state.page=1;};
  $('company').addEventListener('change',event=>{ state.company=event.target.value;if(state.peer===state.company)state.peer='';resetFilters();load(); });
  $('mode').addEventListener('change',event=>{state.mode=event.target.value;resetFilters();load();});
  $('periods').addEventListener('click',event=>{ const key=event.target.dataset.period; if(key){state.period=key;state.page=1;load();} });
  $('watch-toggle').addEventListener('click',()=>{
    watchlist=watchlist.includes(state.company)?watchlist.filter(key=>key!==state.company):[...watchlist,state.company];
    save('marketpulse-watchlist',JSON.stringify(watchlist));
    renderWatch();
  });
  $('chart-mode')?.addEventListener('click',event=>{
    if (!event.target.dataset.chart) return;
    candle=event.target.dataset.chart;
    document.querySelectorAll('[data-chart]').forEach(button=>button.setAttribute('aria-pressed',String(button.dataset.chart===candle)));
    renderCharts();
  });
  $('peer')?.addEventListener('change',event=>{state.peer=event.target.value;load();});
  $('horizon')?.addEventListener('change',event=>{
    state.horizon=Number(event.target.value); model=null; renderModels(null);
    history.replaceState(null,'',location.pathname+'?'+query());syncExports();loadModels();
  });
  $('scenario')?.addEventListener('change',renderCharts);
  $('train')?.addEventListener('click',()=>loadModels(true));
  $('refresh')?.addEventListener('click',event=>provider('refresh',event.currentTarget));
  $('score')?.addEventListener('click',event=>provider('score',event.currentTarget));
  $('news-form')?.addEventListener('submit',event=>{
    event.preventDefault();
    filters.forEach(key=>{state[key]=$(key).value;});
    state.page=1;
    load();
  });
  $('news-form')?.addEventListener('reset',()=>{resetFilters();setTimeout(()=>load());});
  $('prev')?.addEventListener('click',()=>{state.page=Math.max(1,state.page-1);load();});
  $('next')?.addEventListener('click',()=>{state.page++;load();});
  $('import-form')?.addEventListener('submit',async event=>{
    event.preventDefault();
    const body=new FormData();
    const company=state.company;
    const form=$('import-form');
    const button=form.querySelector('[type="submit"]');
    button.disabled=true;
    body.append('file',$('csv-file').files[0]);
    try {
      const result=await api('import',{method:'POST',body});
      if (state.company!==company || state.mode!=='real') return;
      form.reset();
      await load({quiet:true});
      notice([result.message,...result.warnings].join('\n'));
    } catch(error) {notice(error.message,true);}
    finally {button.disabled=false;}
  });
  $('play-form')?.addEventListener('submit',async event=>{
    event.preventDefault();
    const button=event.currentTarget.querySelector('button'), mode=state.mode;
    button.disabled=true;
    text('play-result','Analyzing text…');
    try {
      const response=await api('playground',{method:'POST',body:JSON.stringify({text:$('sample').value})});
      let result=response.result;
      while (!result && state.mode===mode) {
        await delay(750);
        const {job}=await api('playground',{extra:{job:response.id}});
        if (job.state==='error') throw new Error(job.message);
        if (job.state==='done') result=job.message;
      }
      if (result && state.mode===mode) {
        text('play-result',cap(result.label)+' · '+result.model+' · score '+signed(result.score)+'. '+
          labels.map(label=>cap(label)+' '+pct(result[label],1)).join(' · ')+'. The score is P(positive) − P(negative).');
      }
    } catch (error) {text('play-result',error.message);}
    finally {button.disabled=false;}
  });
  load();
})();
