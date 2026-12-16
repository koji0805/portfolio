'use strict';
// Only the public page and feeds go to Pages. The offline build and preview
// use exactly the same data that an already-open tab can fetch from the published JSON files.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const preview = require('./preview.cjs');
const data = JSON.parse(fs.readFileSync('news.json','utf8'));
assert(Number.isFinite(Date.parse(data.updated)) && data.items.length);
assert(data.items.every(a=>/^https:\/\//.test(a.url)&&a.title&&/^\d{4}-\d\d-\d\d$/.test(a.date)));
const broadcasts=JSON.parse(fs.readFileSync('broadcasts.json','utf8'));
assert(Number.isFinite(Date.parse(broadcasts.updated)) && broadcasts.sources.length);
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
function embed(app,id,value){
  const tag='<script id="'+id+'" type="application/json">';
  assert(app.includes(tag));
  const start=app.indexOf(tag)+tag.length,end=app.indexOf('</script>',start);
  assert(end>start);
  return app.slice(0,start)+JSON.stringify(value).replaceAll('<','\\u003c')+app.slice(end);
}
page=replacePart(page,'app-file',app=>{
  const updated=embed(embed(app,'newsdata',data),'broadcasts',broadcasts);
  screen=preview(updated);
  assert(screen.includes(data.items[0].date.replaceAll('-','.')));
  return updated;
});
page=replacePart(page,'app-screen',()=>screen);
fs.mkdirSync('_site',{recursive:true});
// Offline exports embed both icons. Pages serves the same PNGs at stable URLs.
const iconTag=page.match(/<link rel="icon" id="site-icon" [^>]+>/)[0];
const publicIcons=iconTag.replace(/(href|data-report)="data:image\/png;base64,([^"]+)"/g,(_,attr,base64)=>{
  const name=attr==='href'?'favicon.png':'ohtani-17.png';
  const png=Buffer.from(base64,'base64');
  assert.equal(png.subarray(0,8).toString('hex'),'89504e470d0a1a0a');
  fs.writeFileSync('_site/'+name,png);
  return attr+'="'+name+'"';
});
assert(publicIcons.includes('href="favicon.png"')&&publicIcons.includes('data-report="ohtani-17.png"'));
page=page.replace(iconTag,publicIcons);
fs.writeFileSync('_site/index.html',page);
fs.copyFileSync('broadcasts.json','_site/broadcasts.json');
fs.copyFileSync('news.json','_site/news.json');
console.log('Latest article (JST):',data.items[0].date,'Total:',data.items.length);
