'use strict';
// Render the same app template used in the interactive view, without browser storage or network.
const vm = require('node:vm');
const assert = require('node:assert/strict');
module.exports = function preview(app) {
  const logic = app.split('<script>').at(-1).split('</script>')[0];
  assert(logic.includes('function homePage()'));
  const nodes = new Map();
  function select(key){
    if(!nodes.has(key))nodes.set(key,{
      innerHTML:'',textContent:'',classList:{toggle(){}},setAttribute(){},addEventListener(){}
    });
    return nodes.get(key);
  }
  for(const id of ['mlbdata','newsdata','broadcasts']){
    select('#'+id).textContent=app.split('<script id="'+id+'" type="application/json">')[1].split('</script>')[0];
  }
  const date=Date.parse(JSON.parse(select('#newsdata').textContent).updated);
  assert(Number.isFinite(date));
  select('#portrait').innerHTML='<!--portrait-->';
  vm.runInNewContext(logic,{
    document:{querySelector:select,querySelectorAll:()=>[],addEventListener(){}},
    navigator:{onLine:false},window:{addEventListener(){}},location:{hash:'#home'},
    Date:class extends Date{static now(){return date}}
  },{timeout:3000});
  const header=app.slice(app.indexOf('<header>'),app.indexOf('</header>')+9)
    .replace('href="#home">ホーム','href="#home" aria-current="page">ホーム')
    .replace(/(id="asof"[^>]*>)/,'$1'+select('#asof').textContent)
    .replace(/(id="refresh"[^>]*>)/,'$1'+select('#refresh').innerHTML)
    .replace(/(id="saved"[^>]*>)/,'$1'+select('#saved').innerHTML);
  const html=header+'<main class="wrap" id="main">'+select('#main').innerHTML+'</main>';
  assert(html.includes('<!--portrait-->') && html.includes('最新ニュース') && html.includes('home-feed'));
  assert(!/<script\b/i.test(html));
  return html;
};
