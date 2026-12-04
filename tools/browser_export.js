// Yedek veri toplama yöntemi: Python istekleri engellenirse kullanın.
// 1) Tarayıcıda https://www.ilan.gov.tr/ilan/tum-ilanlar sayfasını açın
// 2) F12 > Console sekmesine bu dosyanın içeriğini yapıştırıp Enter'a basın
// 3) İnen ihale_export.json dosyasını: python -m ihalebot import ihale_export.json
(async (SAYFA = 50) => {
  const h = {'content-type':'application/json-patch+json','accept':'text/plain','x-request-origin':'IGT-UI','x-requested-with':'XMLHttpRequest'};
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const list = [], det = {};
  for (let p = 1; p <= SAYFA; p++) {
    const r = await fetch('/api/api/services/app/Ad/AdsByFilter', {method:'POST', headers:h,
      body: JSON.stringify({keys:{ats:[3], ...(p>1?{currentPage:[p]}:{})}, skipCount:(p-1)*20, maxResultCount:20})}).then(r=>r.json());
    const ads = r.result.ads || []; if (!ads.length) break; list.push(...ads);
    console.log(`liste sayfa ${p}: ${list.length}`); await sleep(250);
  }
  const ids = [...new Set(list.map(a => a.id))]; let i = 0;
  async function worker() { while (i < ids.length) { const id = ids[i++];
    try { const x = (await fetch('/api/api/services/app/AdDetail/GetAdDetail?id='+id, {headers:h}).then(r=>r.json())).result;
      det[id] = {filters:x.adTypeFilters, categories:(x.categories||[]).map(c=>c.name), county:x.addressCountyName,
        advertiserCode:x.advertiserCode, attrEstimatedPrice:x.attrEstimatedPrice, attrAssurancePrice:x.attrAssurancePrice,
        attrAuctionDate:x.attrAuctionDate, files:x.files, hitCount:x.hitCount, content:x.content};
    } catch (e) { console.warn(id, e); }
    if (Object.keys(det).length % 100 === 0) console.log(`detay ${Object.keys(det).length}/${ids.length}`);
    await sleep(150); } }
  await Promise.all([worker(), worker(), worker(), worker()]);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify({list, det})], {type:'application/json'}));
  a.download = 'ihale_export.json'; a.click();
  console.log('Bitti:', ids.length, 'ilan');
})();
