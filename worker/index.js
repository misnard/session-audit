// Write-only collection of session-audit reports.
// POST /submit  (Bearer SUBMIT_TOKEN, shared with devs) -> stores one report, returns its id
// GET  /export  (Bearer ADMIN_TOKEN, owner only)        -> every report
// No route lets a submitter read anything back.
const deny = (s, m) => new Response(m, { status: s });

export default {
  async fetch(req, env) {
    if (!env.SUBMIT_TOKEN || !env.ADMIN_TOKEN) return deny(500, "tokens not configured");
    const { pathname } = new URL(req.url);
    const auth = req.headers.get("authorization");

    if (req.method === "POST" && pathname === "/submit") {
      if (auth !== `Bearer ${env.SUBMIT_TOKEN}`) return deny(401, "unauthorized");
      const report = await req.text();
      if (!report.trim() || report.length > 200_000) return deny(413, "empty or too large");
      let audit = null;
      const m = report.match(/```json audit\s*([\s\S]*?)```/);
      try { if (m) audit = JSON.stringify(JSON.parse(m[1])); } catch {}
      const id = crypto.randomUUID();
      await env.DB.prepare("INSERT INTO audits (id, created_at, pseudo, audit, report) VALUES (?, ?, ?, ?, ?)")
        .bind(id, new Date().toISOString(), (req.headers.get("x-pseudo") || "anonyme").slice(0, 64), audit, report)
        .run();
      return Response.json({ id, audit_parsed: audit !== null });
    }

    if (req.method === "GET" && pathname === "/export") {
      if (auth !== `Bearer ${env.ADMIN_TOKEN}`) return deny(401, "unauthorized");
      const { results } = await env.DB.prepare("SELECT * FROM audits ORDER BY created_at").all();
      return Response.json(results.map((r) => ({ ...r, audit: r.audit && JSON.parse(r.audit) })));
    }

    return deny(404, "not found");
  },
};
