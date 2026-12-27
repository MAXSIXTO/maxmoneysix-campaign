// Duplicate-protection ledger: D1 binding DB, secret LEDGER_SECRET. Only these statements run.
const ALLOWED = new Set([
  "CREATE TABLE IF NOT EXISTS youtube_uploads (day TEXT PRIMARY KEY, sha256 TEXT UNIQUE, video_id TEXT)",
  "INSERT OR IGNORE INTO youtube_uploads (day, sha256) VALUES (?, ?)",
  "DELETE FROM youtube_uploads WHERE day = ? AND video_id IS NULL",
  "UPDATE youtube_uploads SET video_id = ? WHERE day = ?",
]);

export default {
  async fetch(request, env) {
    if (request.method !== "POST" || !env.LEDGER_SECRET ||
        request.headers.get("Authorization") !== `Bearer ${env.LEDGER_SECRET}`) {
      return new Response("unauthorized", { status: 401 });
    }
    const { sql, params = [] } = await request.json();
    if (!ALLOWED.has(sql)) return new Response("not allowed", { status: 400 });
    const done = await env.DB.prepare(sql).bind(...params).run();
    return Response.json({ success: true, result: [{ meta: { changes: done.meta.changes } }] });
  },
};
