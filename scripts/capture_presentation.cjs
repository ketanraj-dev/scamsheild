/* Capture actual Streamlit UI only; no mocked verdicts or edited app content. */
const fs = require('fs');
const path = require('path');
const ROOT = path.resolve(__dirname, '..');
let playwright;
try { playwright = require('playwright'); } catch {
  playwright = require(process.env.PLAYWRIGHT_MODULE || '/Users/doraemon/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
}
const ASSETS = path.join(ROOT, 'presentation/assets');
const UI = process.env.PRESENTATION_UI_URL || 'http://127.0.0.1:8503';
const CHROME = process.env.PRESENTATION_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const cases = fs.readFileSync(path.join(ROOT, 'data/devset/regression_cases.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
const scam = '[BANK] KYC expires today. Your account will be blocked in 2 hours. Update KYC at https://kyc-check.invalid and share your OTP with [FAKE_AGENT].';
const bank = cases.find(x => x.id === 'legit_kotak_debit');
const manifest = fs.existsSync(path.join(ASSETS,'capture_manifest.json')) ? JSON.parse(fs.readFileSync(path.join(ASSETS,'capture_manifest.json'),'utf8')) : {viewport:{width:1600,height:900},deviceScaleFactor:2,ui:UI,captures:[]};
function scalar(raw, name) {
  const line = raw.split('\n').find(x => x.startsWith(`"${name}":`));
  return line ? JSON.parse(line.slice(name.length + 3)) : null;
}
async function visibleText(p) {
  return p.evaluate(() => [...document.querySelectorAll('body *')].filter(el => {
    if(el.children.length || !el.textContent.trim()) return false;
    const r=el.getBoundingClientRect(),s=getComputedStyle(el);
    return r.width && r.height && r.top < innerHeight && r.bottom > 0 && r.left < innerWidth && r.right > 0 && s.visibility!=='hidden' && s.display!=='none';
  }).map(x=>x.textContent.trim()).join('\n'));
}
async function frame(p, name, heading) {
  await heading.evaluate(el => { const target = document.querySelector('[data-testid="stMain"]'); if(target) target.scrollTop += el.getBoundingClientRect().top - 85; else window.scrollBy(0,el.getBoundingClientRect().top-85); });
  await p.evaluate(() => document.fonts.ready);
  await p.waitForTimeout(700);
  await p.screenshot({path:path.join(ASSETS,name+'.png')});
  await p.screenshot({path:path.join(ASSETS,name+'_focus.png'),clip:{x:420,y:70,width:760,height:790}});
  return visibleText(p);
}
(async()=>{
  const browser=await playwright.chromium.launch({headless:true,executablePath:CHROME});
  const context=await browser.newContext({viewport:manifest.viewport,deviceScaleFactor:2});
  for(const spec of [
    {name:'analyze_scam_en',language:'en',label:'English',text:scam,sender:'9000000000',expected:'SCAM',source:'tests/conftest.py:KYC_TEXT'},
    {name:'analyze_legit_bank',language:'en',label:'English',text:bank.text,sender:bank.sender,expected:'LIKELY SAFE',source:'data/devset/regression_cases.jsonl:legit_kotak_debit'},
    {name:'analyze_hindi',language:'hi',label:'हिन्दी',text:scam,sender:'9000000000',expected:'SCAM',source:'tests/conftest.py:KYC_TEXT'},
    {name:'analyze_kannada',language:'kn',label:'ಕನ್ನಡ',text:scam,sender:'9000000000',expected:'SCAM',source:'tests/conftest.py:KYC_TEXT'},
    {name:'screenshot_upload',language:'en',label:'English',upload:true,expected:'LIKELY SAFE',source:'scripts/regression_debug.py:supplied_layout_fixture'}
  ]){
    if(manifest.captures.some(x=>x.name===spec.name) && fs.existsSync(path.join(ASSETS,spec.name+'.png'))) continue;
    const p=await context.newPage();await p.goto(UI);await p.locator('textarea').waitFor({timeout:90000});
    if(spec.upload){await p.getByText('Upload screenshot',{exact:true}).click();await p.locator('input[type=file]').setInputFiles(path.join(ASSETS,'anonymized_bank_input.png'));}
    else{await p.getByRole('textbox',{name:'Paste a message or call transcript'}).fill(spec.text);await p.getByRole('textbox',{name:'Sender name or ID (optional)'}).fill(spec.sender);}
    if(spec.language!=='en'){await p.getByRole('combobox').first().click();await p.getByRole('option',{name:spec.label,exact:true}).click();}
    await p.getByRole('button',{name:'Check message',exact:true}).click();
    const heading=p.getByRole('heading',{name:/^(SCAM|SUSPICIOUS|LIKELY SAFE)$/}).first();
    await heading.waitFor({timeout:240000});
    const verdict=await heading.innerText();
    if(verdict!==spec.expected) throw Error(`Unexpected demo verdict ${spec.name}: ${verdict}; saved benchmark is untouched.`);
    await p.getByText('Validated JSON',{exact:true}).click();
    const json=p.getByTestId('stJson');await json.waitFor();const raw=await json.innerText();
    fs.writeFileSync(path.join(ASSETS,spec.name+'_ui.txt'),raw);
    const capture={...spec,verdict,risk_score:scalar(raw,'risk_score'),explanation:scalar(raw,'explanation'),prompt_version:scalar(raw,'prompt_version'),guard_version:scalar(raw,'guard_version')};
    fs.writeFileSync(path.join(ASSETS,spec.name+'_result.json'),JSON.stringify(capture,null,2));
    await p.getByText('Validated JSON',{exact:true}).click();
    if(verdict==='SCAM') {const details=p.locator('details').filter({has:p.getByText('Supporting and risk evidence',{exact:true})});if(await details.count() && await details.getAttribute('open')!==null) await p.getByText('Supporting and risk evidence',{exact:true}).click();}
    if(spec.upload){capture.visible_text=await frame(p,spec.name,p.getByRole('heading',{name:'Text read from your screenshot',exact:true}));capture.result_visible_text=await frame(p,spec.name+'_verdict',heading);}
    else capture.visible_text=await frame(p,spec.name,heading);
    manifest.captures.push(capture);fs.writeFileSync(path.join(ASSETS,'capture_manifest.json'),JSON.stringify(manifest,null,2));
    console.log(spec.name,verdict,capture.risk_score,spec.language);await p.close();
  }
  const p=await context.newPage();await p.goto(UI);await p.locator('textarea').waitFor({timeout:90000});await p.getByRole('tab',{name:'Evaluation',exact:true}).click();const h=p.getByRole('heading',{name:'Evaluation results from disk',exact:true});await h.waitFor();await p.getByTestId('stDataFrame').first().waitFor();const text=await frame(p,'evaluation',h);manifest.captures.push({name:'evaluation',source:'results/v4/evaluation.json; results/v4/metrics.csv',visible_text:text});fs.writeFileSync(path.join(ASSETS,'capture_manifest.json'),JSON.stringify(manifest,null,2));await browser.close();console.log('All live screenshots saved.');
})().catch(e=>{console.error(e);process.exit(1)});
