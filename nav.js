const {chromium}=require('playwright');(async()=>{const b=await chromium.launch();
for(const w of [1510,1366,1200,1120]){const p=await b.newPage({viewport:{width:w,height:300}});await p.goto('file://'+process.cwd()+'/index.html');await p.waitForTimeout(500);await p.screenshot({path:'../nav_'+w+'.png',clip:{x:0,y:0,width:w,height:90}});
const o=await p.evaluate(()=>{const f=document.querySelector('.links a[href="#faq"]').getBoundingClientRect();const j=document.querySelector('.nav-right').getBoundingClientRect();const br=document.querySelector('.brand')?.getBoundingClientRect();const ab=document.querySelector('.links a').getBoundingClientRect();return [Math.round(j.left-f.right), br?Math.round(ab.left-br.right):null]});console.log(w,o);}
await b.close();})();
