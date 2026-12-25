/* Local-only browser check. Start checks/bitrix_status.py --serve, then
 * OSK_STATUS_TEST_URL=http://127.0.0.1:PORT node checks/bitrix_status_ui.cjs
 * Requires Playwright; set CHROME_EXECUTABLE for an existing Chromium/Chrome. */
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const addr=process.env.OSK_STATUS_TEST_URL;
if(!/^http:\/\/127\.0\.0\.1:[0-9]+$/.test(addr||''))throw Error('Use the isolated local fixture only');
const out=process.env.OSK_STATUS_TEST_OUTPUT||'/tmp';
const launch={headless:true,args:['--disable-background-networking','--disable-sync','--no-first-run']};
if(process.env.CHROME_EXECUTABLE)launch.executablePath=process.env.CHROME_EXECUTABLE;
(async()=>{
 const browser=await chromium.launch(launch);
 try{
  for(const [name,w,h,mobile] of [['desktop',1440,1000,false],['iPhone',393,852,true]]){
   const ctx=await browser.newContext({viewport:{width:w,height:h},isMobile:mobile,hasTouch:mobile,locale:'ru-RU',acceptDownloads:true});
   await ctx.route('**/*',r=>!r.request().url().startsWith(addr+'/')?r.abort():r.continue());
   const page=await ctx.newPage(),errors=[];
   page.on('pageerror',err=>errors.push(err.message));
   await page.goto(addr+'/login?next=/admin/');
   await page.locator('#login').selectOption('status-test-owner');
   await page.locator('#password').fill('synthetic-only-password');
   await Promise.all([page.waitForURL('**/admin/'),page.locator('button[type=submit]').click()]);
   // The existing login session is used. No Basic authentication or second
   // password input is added by the status tool.
   const cookies=await ctx.cookies();
   assert(cookies.some(c=>c.name==='osk_session'&&c.secure&&c.httpOnly));
   await page.locator('[data-section="bitrix"]').click();
   const card=page.locator('#bitrix-status-card');
   await card.waitFor();
   const preview=page.locator('#bitrix-status-preview'),apply=page.locator('#bitrix-status-apply'),confirm=page.locator('#bitrix-status-confirm');
   assert(await preview.isVisible());
   assert.equal(await card.locator('input[type=password]').count(),0);
   assert(await apply.isDisabled());
   await preview.click();
   await page.locator('#bitrix-status-review').waitFor();
   const counts=await page.locator('#bitrix-status-counts').innerText();
   assert(counts.includes('Подтверждённых уникальных ID\n4'));
   assert(counts.includes('Изменятся\n5'));
   assert(counts.includes('Защищённые карточки (пропущены)\n2'));
   assert(counts.includes('Карточек в корзине (не участвуют)\n1'));
   assert(await apply.isDisabled());
   assert(!((await card.innerText()).includes('fake@example.test')));
   await card.scrollIntoViewIfNeeded();
   const rect=await card.boundingBox();
   assert(rect.x>=0&&rect.x+rect.width<=w+1,JSON.stringify(rect));
   assert(await card.evaluate(el=>el.scrollWidth<=el.clientWidth+1),'card horizontally overflows');
   await page.screenshot({path:path.join(out,'bitrix-status-'+name+'-preview.png'),fullPage:true});
   if(!mobile){
    await page.locator('[data-section="overview"]').click();
    await page.locator('[data-section="bitrix"]').click();
    assert(!(await page.locator('#bitrix-status-review').isVisible()));
   }else{
    await confirm.check();
    assert(await apply.isEnabled());
    await apply.click();
    await page.locator('#bitrix-status-message').getByText('Обновлено: 5 карточек.',{exact:false}).waitFor();
    const backup=page.locator('#bitrix-status-snapshot');
    assert(await backup.isVisible());
    const [download]=await Promise.all([page.waitForEvent('download'),backup.click()]);
    assert(/^osk-bitrix-status-[A-Za-z0-9_-]{32}\.json$/.test(download.suggestedFilename()));
    const data=JSON.parse(fs.readFileSync(await download.path(),'utf8'));
    assert.equal(data.records.length,5);
    assert(JSON.stringify(data).indexOf('fake@example.test')===-1);
    await page.screenshot({path:path.join(out,'bitrix-status-'+name+'-result.png'),fullPage:true});
    await preview.click();
    await page.locator('#bitrix-status-review').waitFor();
    assert((await page.locator('#bitrix-status-counts').innerText()).includes('Изменятся\n0'));
    assert(await apply.isDisabled());
   }
   assert.equal(errors.length,0,errors.join('; '));
   console.log(name+' PASS: signed-in session, progress, counts, confirm, no overflow'+(mobile?', atomic update, snapshot and recheck':''));
   await ctx.close();
  }
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exit(1)});
