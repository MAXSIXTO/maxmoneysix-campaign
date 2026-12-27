const base = 'https://maxmoneysix-campaign.onrender.com';
async function read(path) {
  let failure;
  for (let attempt = 1; attempt <= 2; attempt++) {
    try { return await requestJSON(path); }
    catch (err) {
      failure = err;
      console.warn("Render check failed", path, attempt, err.name, err.status || 0);
      if (err.status >= 400 && err.status < 500 && err.status !== 408) break;
    }
  }
  throw failure;
}
async function requestJSON(path) {
  const response = await fetch(base + path, {redirect:'error',cache:'no-store',signal:AbortSignal.timeout(90000)});
  if (!response.ok) throw Object.assign(Error('Render HTTP error'), {status:response.status});
  return response.json();
}
export default {
  async scheduled(event, env) {
    const slot = Math.floor(event.scheduledTime / 600000);
    let healthy = false;
    try { healthy = (await read('/ok')).ok === true; }
    finally {
      await env.DB.prepare('INSERT OR REPLACE INTO mm6_health VALUES (?,?,?)')
        .bind(slot,new Date().toISOString(),healthy ? 200 : 0).run();
    }
    if (!healthy) throw Error('Render health failed');
    if (slot % 144 === 0) {
      await env.DB.prepare('DELETE FROM mm6_health WHERE slot < ?').bind(slot-4320).run();
      await env.DB.prepare("DELETE FROM mm6_scans WHERE captured < ?").bind(new Date(Date.now()-29*86400000).toISOString()).run();
    }
    const sched = await read('/schedule');
    if (sched.scheduler?.mode !== 'research_only') return;
    const data = await read('/trends/latest');
    if (!data.candidates?.length || data.candidates.length > 50 ||
        !data.candidates.every(row=>row.platform === 'youtube' && /^[\w-]{11}$/.test(row.video_id)))
      throw Error('Invalid snapshot');
    const capture = new Date(data.captured_at).toISOString();
    if (Math.abs(Date.now()-Date.parse(capture)) > 7*3600000) throw Error('Stale snapshot');
    await env.DB.prepare('INSERT OR IGNORE INTO mm6_scans VALUES (?,?)')
      .bind(capture,JSON.stringify(data)).run();
  }
};

