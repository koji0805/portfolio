'use strict';
// Only the public page and feed go to Pages. The offline build and preview
// use exactly the same data that an already-open tab can fetch from news.json.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const preview = require('./preview.cjs');
const data = JSON.parse(fs.readFileSync('news.json','utf8'));
assert(Number.isFinite(Date.parse(data.updated)) && data.items.length);
assert(data.items.every(a=>/^https:\/\//.test(a.url)&&a.title&&/^\d{4}-\d\d-\d\d$/.test(a.date)));
function replacePart(html,id,make){
  const marker='id="'+id+'">';
  const pos=html.indexOf(marker), start=pos+marker.length, end=html.indexOf('</script>',start);
  assert(pos>=0 && end>start);
  const orig=Buffer.from(html.slice(start,end),'base64').toString('utf8');
  return html.slice(0,start)+Buffer.from(make(orig)).toString('base64')+html.slice(end);
}
let page=fs.readFileSync('index.html','utf8');
assert(!page.includes('id="editor"') && !page.includes('id="show-editor"'));
let screen;
page=replacePart(page,'app-file',app=>{
  const tag='<script id="newsdata" type="application/json">';
  assert(app.includes(tag));
  const start=app.indexOf(tag)+tag.length,end=app.indexOf('</script>',start);
  assert(end>start);
  const updated=app.slice(0,start)+JSON.stringify(data).replaceAll('<','\\u003c')+app.slice(end);
  screen=preview(updated);
  assert(screen.includes(data.items[0].date.replaceAll('-','.')));
  return updated;
});
page=replacePart(page,'app-screen',()=>screen);
fs.mkdirSync('_site',{recursive:true});
fs.writeFileSync('_site/index.html',page);
fs.copyFileSync('news.json','_site/news.json');
console.log('Latest article (JST):',data.items[0].date,'Total:',data.items.length);
