const charts = (() => {
  const base = {
    margin: { l:57, r:22, t:8, b:39 },
    font: { family:'Inter, system-ui, sans-serif', size:10 },
    hovermode:'x unified', showlegend:false,
    xaxis: { zeroline:false, nticks:7 }, yaxis: { zeroline:false, nticks:6, automargin:true },
    dragmode:'zoom'
  };
  const config = {
    displaylogo:false, responsive:true, scrollZoom:false,
    modeBarButtonsToRemove:['lasso2d','select2d','toggleSpikelines','hoverCompareCartesian','hoverClosestCartesian']
  };
  const palette = () => {
    const style = getComputedStyle(document.documentElement);
    const keys = ['text','muted','surface','bg','line','grid','accent','up','down','flat','amber'];
    return Object.fromEntries(keys.map(key => [key, style.getPropertyValue('--' + key).trim()]));
  };
  const by = (rows,key) => rows.map(row => row[key]);
  const dates = rows => by(rows, 'date').map(value => value.slice(0,10));
  const c = () => palette();
  function show(id, traces, options={}, empty='No data in this window.') {
    const host = document.getElementById(id);
    if (!host) return;
    if (!traces.length || typeof Plotly === 'undefined') {
      if (host.data) Plotly.purge(host);
      host.textContent = traces.length ? 'Chart library unavailable.' : empty;
      host.classList.add('empty');
      return;
    }
    if (host.classList.contains('empty')) host.textContent = '';
    host.classList.remove('empty');
    const colors = c();
    const axis = {gridcolor:colors.grid, color:colors.muted, showline:true, linecolor:colors.line};
    const result = Plotly.react(host, traces, {
      ...base, ...options, paper_bgcolor:'transparent', plot_bgcolor:'transparent',
      font:{...base.font,color:colors.muted}, hoverlabel:{ bgcolor:colors.surface, bordercolor:colors.line, font:{color:colors.text} },
      xaxis:{...base.xaxis,...axis,...options.xaxis}, yaxis:{...base.yaxis,...axis,...options.yaxis},
      legend:{orientation:'h',x:0,y:-0.18,font:{size:10},...options.legend},
    }, config);
    result.catch(() => {
      host.textContent = 'This chart could not be rendered.';
      host.classList.add('empty');
    });
  }
  function line(x,y,name,color,extra={}) {
    return {type:'scatter',mode:'lines',x,y,name,line:{color,width:1.8},...extra};
  }
  function price(rows, kind) {
    const colors=c(), x=dates(rows);
    if (!rows.length) return show('price', []);
    const series = kind === 'candle' ? {
      type:'candlestick', name:'Daily OHLC', x, open:by(rows,'open'), high:by(rows,'high'),
      low:by(rows,'low'), close:by(rows,'close'), increasing:{line:{color:colors.up,width:1},fillcolor:colors.up},
      decreasing:{line:{color:colors.down,width:1},fillcolor:colors.down}, whiskerwidth:0.4,
    } : line(x,by(rows,'close'),'Close',colors.accent);
    const volume = {
      type:'bar', name:'Volume', x, y:by(rows,'volume'), yaxis:'y2', opacity:0.40,
      marker:{color:rows.map(row => row.close >= row.open ? colors.up : colors.down)},
      hovertemplate:'%{y:,.0f} shares<extra></extra>',
    };
    show('price',[series,volume],{
      margin:{l:12,r:59,t:9,b:36},
      xaxis:{type:'date',rangeslider:{visible:false},rangebreaks:[{bounds:['sat','mon']}],showgrid:false},
      yaxis:{domain:[.24,1],side:'right',tickprefix:'₹',tickformat:',.0f'},
      yaxis2:{domain:[0,.19],showgrid:false,showticklabels:false,fixedrange:true,anchor:'x'},
    });
  }
  function donut(distribution) {
    const total=Object.values(distribution).reduce((a,b)=>a+b,0), colors=c();
    if (!total) return show('donut',[],'','No scored headlines.');
    show('donut',[{type:'pie',labels:['Positive','Negative','Neutral'],values:['positive','negative','neutral'].map(label=>distribution[label]),
      hole:.73,sort:false,direction:'clockwise',rotation:16,textinfo:'none',
      marker:{colors:[colors.up,colors.down,colors.flat],line:{color:colors.surface,width:3}},
      hovertemplate:'%{label}: %{value} (%{percent})<extra></extra>',
    }],{margin:{t:5,b:7,l:20,r:20},hovermode:'closest',
      annotations:[{x:.5,y:.52,xref:'paper',yref:'paper',text:'<b>'+total.toLocaleString()+'</b>',showarrow:false,font:{size:22,color:colors.text}},
        {x:.5,y:.35,xref:'paper',yref:'paper',text:'Documents',showarrow:false,font:{size:10,color:colors.muted}}]});
  }
  function topic(id,rows) {
    const colors=c(), x=by(rows,'topic');
    show(id,rows.length ? ['positive','negative','neutral'].map((key,i)=>({
      type:'bar',x,y:by(rows,key),name:key,marker:{color:[colors.up,colors.down,colors.flat][i]},
    })) : [],{barmode:'stack',showlegend:true,margin:{l:44,r:20,t:6,b:82},xaxis:{automargin:true}});
  }
  function sentiment(data) {
    const colors=c(), rows=data.market, x=dates(rows);
    const weekly=data.weekly, wx=dates(weekly);
    show('sentiment-trend', rows.some(row=>row.count>0) ? [
      {type:'bar',x,y:by(rows,'count'),name:'Documents',yaxis:'y2',marker:{color:colors.flat},opacity:.30},
      line(x,by(rows,'sentiment'),'Daily score',colors.flat),
      line(x,by(rows,'ewma'),'7-session EWMA',colors.accent),
    ] : [], {showlegend:true,yaxis:{range:[-1,1]},yaxis2:{overlaying:'y',side:'right',showgrid:false,rangemode:'tozero'},margin:{l:47,r:44,t:9,b:70}});
    show('weekly-heat',weekly.some(row=>row.count>0) ? [{type:'heatmap',x:wx,y:['Positive','Neutral','Negative'],
      z:['positive','neutral','negative'].map(key=>by(weekly,key)),colorscale:[[0,colors.bg],[1,colors.accent]],
      showscale:false,hovertemplate:'%{x}<br>%{y}: %{z}<extra></extra>'}] : [],
    {hovermode:'closest',margin:{l:68,r:12,t:8,b:40}});
    topic('topic-chart',data.topics);
  }
  function drivers(data, state, names) {
    const colors=c(), rows=data.market, x=dates(rows);
    const paired=rows.slice(0,-1).map((row,i)=>[row.sentiment,rows[i+1].return * 100, row.date.slice(0,10)])
      .filter(([score],i)=>score !== null && rows[i+1].return !== null);
    show('scatter-chart',paired.length ? [{type:'scatter',mode:'markers',x:by(paired,0),y:by(paired,1),text:by(paired,2),
      marker:{color:colors.accent,opacity:.65},hovertemplate:'%{text}<br>Sentiment %{x:.2f}<br>Next return %{y:.2f}%<extra></extra>'}] : [],
    {hovermode:'closest',xaxis:{title:'Sentiment score'},yaxis:{ticksuffix:'%'}});
    const lags=data.lag, steps=by(lags,'lag');
    show('lag-chart',lags.some(row=>row.pearson!==null) ? [line(steps,by(lags,'pearson'),'Pearson',colors.accent),
      line(steps,by(lags,'spearman'),'Spearman',colors.up)] : [], {showlegend:true,margin:{l:47,r:18,t:8,b:62}});
    const matrix=data.correlation ? JSON.parse(data.correlation) : {}, columns=Object.keys(matrix);
    const labels={sentiment:'Tone',ewma:'EWMA',return:'Return',volatility:'Volatility',count:'Articles + posts',volume:'Volume'};
    show('matrix-chart',columns.length ? [{type:'heatmap',x:columns.map(k=>labels[k]),y:columns.map(k=>labels[k]),
      z:columns.map(row=>columns.map(key=>matrix[key][row])),zmin:-1,zmax:1,
      colorscale:[[0,colors.down],[.5,colors.bg],[1,colors.up]],showscale:false,hoverongaps:false}] : [],
    {hovermode:'closest',margin:{l:100,r:15,t:9,b:64},xaxis:{tickangle:-25}});
    show('vol-chart',rows.length ? [{type:'bar',x,y:by(rows,'count'),name:'Documents',marker:{color:colors.flat},opacity:.55},
      line(x,by(rows,'volatility').map(v=>v===null ? null : v*100),'Volatility',colors.accent,{yaxis:'y2'})] : [],
    {showlegend:true,margin:{l:43,r:57,t:8,b:64},yaxis2:{overlaying:'y',side:'right',ticksuffix:'%',showgrid:false}});
    const technical=[['close','Close',colors.accent],['sma20','SMA 20',colors.up],['ema20','EMA 20',colors.amber],['upper','Upper band',colors.flat],['lower','Lower band',colors.flat]];
    show('technical-chart',rows.length ? technical.map(([key,name,color])=>line(x,by(rows,key),name,color)) : [],
      {showlegend:true,margin:{l:53,r:14,t:8,b:72},yaxis:{tickprefix:'₹'}});
    show('momentum-chart',rows.length ? [line(x,by(rows,'rsi'),'RSI',colors.accent),
      line(x,by(rows,'macd'),'MACD',colors.up,{yaxis:'y2'}),line(x,by(rows,'macd_signal'),'MACD signal',colors.amber,{yaxis:'y2'})] : [],
    {showlegend:true,margin:{l:44,r:49,t:8,b:64},yaxis:{range:[0,100]},yaxis2:{overlaying:'y',side:'right',showgrid:false}});
    const coverage=rows.filter(row=>row.return!==null);
    show('news-return',coverage.some(row=>row.count>0) ? [{type:'scatter',mode:'markers',x:by(coverage,'count'),
      y:by(coverage,'return').map(v=>Math.abs(v)*100),text:dates(coverage),marker:{color:colors.accent,opacity:.55}}] : [],
    {hovermode:'closest',xaxis:{title:'Documents',dtick:1},yaxis:{ticksuffix:'%'}});
    topic('topic-chart',data.topics);
    const peer=data.comparison;
    if (state.peer) {
      show('peer-chart',peer.length ? ['selected','peer'].map((key,i)=>line(dates(peer),by(peer,key).map(v=>v*100),names[i],[colors.accent,colors.up][i])) : [],
        {showlegend:true,margin:{l:50,r:16,t:8,b:65},yaxis:{ticksuffix:'%'}},'No shared price sessions.');
      show('peer-sentiment',peer.some(row=>row.selected_ewma!==null || row.peer_ewma!==null) ?
        ['selected_ewma','peer_ewma'].map((key,i)=>line(dates(peer),by(peer,key),names[i],[colors.accent,colors.up][i])) : [],
        {showlegend:true,margin:{l:50,r:16,t:8,b:65}},'No sentiment available for comparison.');
    }
  }
  function models(result, historical, horizon, scenario) {
    const colors=c();
    const modelColors={Naive:colors.flat,ARIMA:colors.accent,SARIMAX:colors.up};
    const rows=result.rows.filter(row=>row.horizon===horizon);
    const names=Object.keys(result.diagnostics);
    const actual=rows.filter(row=>row.model==='Naive');
    const rupees={tickprefix:'₹',tickformat:',.0f'};
    const common={showlegend:true,margin:{l:62,r:20,t:9,b:68},yaxis:rupees};
    show('backtest-chart',[line(dates(actual),by(actual,'actual'),'Actual',colors.text),...names.map(name=>{
      const sample=rows.filter(row=>row.model===name);
      return line(dates(sample),by(sample,'prediction'),name,modelColors[name]);
    })],common);
    const selected=result.forecasts[scenario]||result.forecasts.SARIMAX;
    const historicalTail=historical.slice(-65), futureTraces=[
      line(dates(historicalTail),by(historicalTail,'close'),'Historical close',colors.text)
    ];
    for (const [name, values, color, fill] of [
      ['ARIMA',result.forecasts.ARIMA,colors.accent,'rgba(90,141,250,.13)'],
      [scenario==='SARIMAX' ? 'SARIMAX' : 'SARIMAX · '+scenario,selected,colors.up,'rgba(31,174,123,.16)']
    ]) {
      if (!values) continue;
      const fx=result.dates;
      const last=historicalTail.at(-1)?.close;
      futureTraces.push(
        line([result.origin,...fx],[last,...by(values,1)],name+' lower',color,{line:{width:0},showlegend:false,hoverinfo:'skip'}),
        line([result.origin,...fx],[last,...by(values,2)],name+' interval',color,{line:{width:0},fill:'tonexty',fillcolor:fill,showlegend:false,hoverinfo:'skip'}),
        line([result.origin,...fx],[last,...by(values,0)],name,color,{line:{color,width:2,dash:'dot'},mode:'lines+markers'}),
      );
    }
    show('future-chart',futureTraces,common);
    show('errors-chart',names.map(name=>{
      const sample=rows.filter(row=>row.model===name);
      return line(dates(sample),sample.map(row=>row.actual-row.prediction),name,modelColors[name]);
    }),common);
    show('residual-chart',names.map(name=>({type:'histogram',x:result.diagnostics[name].residuals,name,opacity:.52,marker:{color:modelColors[name]}})),
      {barmode:'overlay',showlegend:true,margin:{l:49,r:14,t:8,b:70},hovermode:'closest'});
    const values=result.acf.map((_,i)=>i).slice(1);
    show('acf-chart',[{type:'bar',x:values,y:result.acf.slice(1),name:'ACF',marker:{color:colors.accent}},
      {type:'bar',x:values,y:result.pacf.slice(1),name:'PACF',marker:{color:colors.up}}],
    {barmode:'group',showlegend:true,margin:{l:49,r:14,t:8,b:64}});
  }
  return {price,donut,sentiment,drivers,models};
})();
