import re
from typing import Any
from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from synaps_media.connectors.youtube import YouTubeConnector
import psycopg
from pydantic import BaseModel, Field

from synaps_media.config import settings

app = FastAPI(title="synapsMEDIA", version="0.2.0")


class BrainWebhookPayload(BaseModel):
    event: str
    product_slug: str
    title: str
    asset_file_path: str
    source_system: str = "synapsBRAIN"
    caption: str | None = None
    hashtags: list[str] = Field(default_factory=list)
    channels: list[str] = Field(default_factory=lambda: ["youtube", "instagram", "bandcamp"])


class ClipRequest(BaseModel):
    asset_id: str
    variant_key: str
    target_channel: str
    start_ms: int = 0
    duration_ms: int = 15000
    aspect_ratio: str = "audio_only"
    target_lufs: float = -14.0


@app.get("/", response_class=HTMLResponse)
def web_ui() -> str:
    return """<!doctype html>
<html lang="de">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>synapsMEDIA · 19" Rack</title>
  <style>
    :root {
      --bg: #0b0d10;
      --rack: #11151b;
      --slot: #161b22;
      --line: #262e39;
      --text: #e6edf3;
      --muted: #8b949e;
      --accent: #3fb950;
      --warn: #d29922;
      --danger: #f85149;
      --link: #58a6ff;
      --mono: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      background: var(--bg);
      color: var(--text);
      font-family: system-ui, -apple-system, Segoe UI, Roboto, sans-serif;
      font-size: 13px;
    }
    .rack-wrap { max-width: 1480px; margin: 0 auto; padding: 12px; display: flex; flex-direction: column; gap: 10px; }
    .rack-bar {
      display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
      background: var(--rack); border: 1px solid var(--line); border-radius: 6px; padding: 8px 12px;
    }
    .rack-title { display: flex; align-items: center; gap: 10px; font-weight: 600; letter-spacing: .04em; }
    .led { width: 8px; height: 8px; border-radius: 999px; background: var(--accent); box-shadow: 0 0 8px var(--accent); }
    .led.warn { background: var(--warn); box-shadow: 0 0 8px var(--warn); }
    .kpi-strip { display: grid; grid-template-columns: repeat(4, minmax(160px, 1fr)); gap: 8px; }
    .kpi { background: var(--rack); border: 1px solid var(--line); border-radius: 6px; padding: 8px 10px; }
    .kpi-lbl { font-size: 10px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); }
    .kpi-val { font-family: var(--mono); font-size: 18px; font-weight: 700; margin-top: 2px; color: var(--accent); }
    .rack-grid-2 { display: grid; grid-template-columns: 1.35fr 1fr; gap: 10px; }
    .panel { background: var(--rack); border: 1px solid var(--line); border-radius: 6px; padding: 10px 12px; }
    .panel-head {
      display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
      border-bottom: 1px solid var(--line); padding-bottom: 6px; margin-bottom: 8px;
    }
    .panel-title { font-size: 11px; text-transform: uppercase; letter-spacing: .08em; font-weight: 700; }
    .meta { color: var(--muted); font-size: 11px; font-family: var(--mono); }
    .row-actions { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; }
    input, select, textarea, button {
      background: var(--slot); color: var(--text); border: 1px solid var(--line);
      border-radius: 4px; padding: 5px 8px; font-size: 12px; font-family: inherit;
    }
    textarea { resize: vertical; min-height: 54px; font-family: var(--mono); font-size: 11px; }
    button { cursor: pointer; font-weight: 600; }
    button:hover { border-color: var(--link); }
    button.primary { background: #1f6feb; border-color: #388bfd; color: #fff; }
    button.danger { border-color: #6e2b2b; color: #ffa198; }
    .yt-grid { display: grid; grid-template-columns: repeat(12, 1fr); gap: 8px; }
    .c-3 { grid-column: span 3; } .c-4 { grid-column: span 4; } .c-6 { grid-column: span 6; } .c-8 { grid-column: span 8; } .c-12 { grid-column: span 12; }
    .field { display: flex; flex-direction: column; gap: 3px; }
    .field > span { font-size: 10px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
    .chk { display: inline-flex; align-items: center; gap: 5px; font-size: 11px; color: var(--muted); padding-top: 14px; }
    table { width: 100%; border-collapse: collapse; font-size: 12px; }
    th, td { border-bottom: 1px solid var(--line); padding: 6px 6px; text-align: left; vertical-align: middle; }
    th { font-size: 10px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); }
    a { color: var(--link); text-decoration: none; }
    a:hover { text-decoration: underline; }
    .pill { display: inline-block; padding: 1px 6px; border-radius: 3px; border: 1px solid var(--line); background: var(--slot); font-family: var(--mono); font-size: 10px; }
    .ok { color: var(--accent); } .err { color: var(--danger); }
    @media (max-width: 1024px) {
      .kpi-strip, .rack-grid-2 { grid-template-columns: 1fr; }
      .c-3, .c-4, .c-6, .c-8 { grid-column: span 12; }
    }
  </style>
</head>
<body>
  <div class="rack-wrap">
    <header class="rack-bar">
      <div class="rack-title">
        <span class="led" id="api-led"></span>
        <span>synapsMEDIA</span>
        <span class="meta">10.1.1.190:8101 · synaps_media</span>
      </div>
      <div class="row-actions">
        <button type="button" onclick="refreshAll()">Refresh Rack</button>
      </div>
    </header>

    <section class="kpi-strip">
      <div class="kpi"><div class="kpi-lbl">DB / API</div><div class="kpi-val" id="kpi-health">...</div></div>
      <div class="kpi"><div class="kpi-lbl">Queued Clips</div><div class="kpi-val" id="kpi-queue">...</div></div>
      <div class="kpi"><div class="kpi-lbl">Posts / Targets</div><div class="kpi-val" id="kpi-posts">...</div></div>
      <div class="kpi"><div class="kpi-lbl">YT Views Total</div><div class="kpi-val" id="kpi-yt-views">...</div></div>
    </section>

    <div class="rack-grid-2">
      <section class="panel">
        <div class="panel-head"><span class="panel-title">Posts &amp; Kanal-Targets</span></div>
        <table id="posts-table"><thead><tr><th>Titel / Slug</th><th>Kanal</th><th>Ext-ID</th><th>Status</th></tr></thead><tbody></tbody></table>
      </section>
      <section class="panel">
        <div class="panel-head"><span class="panel-title">Interaktionen (Aggregiert)</span></div>
        <table id="summary-table"><thead><tr><th>Kanal</th><th>Typ</th><th>Summe</th><th>Events</th></tr></thead><tbody></tbody></table>
      </section>
    </div>

    <section class="panel" id="yt-studio-rack">
      <div class="panel-head">
        <div>
          <span class="panel-title">YouTube Studio · Upload &amp; Channel Rack</span>
          <span class="meta" id="yt-auth-meta" style="margin-left:8px;">Lade Channel-Status...</span>
        </div>
        <div class="row-actions">
          <button type="button" onclick="syncYtStats()">Stats Sync</button>
          <button type="button" onclick="loadYtVideos()">Videos Reload</button>
          <button type="button" onclick="loadMediaCandidates()">Scan Media</button>
        </div>
      </div>

      <form id="yt-upload-form" onsubmit="uploadYtVideo(event)" class="yt-grid">
        <label class="field c-4"><span>Quelle (BINAURAL FLAC / MP4 / Clips)</span>
          <select id="yt-candidate" onchange="onCandidatePick()"><option value="">-- Kandidaten laden --</option></select>
        </label>
        <label class="field c-5"><span>Lokaler Pfad</span>
          <input id="yt-file-path" placeholder="/opt/synapsMEDIA/exports/.../video.mp4" required />
        </label>
        <label class="field c-3"><span>Cover / Visualizer (optional fuer FLAC)</span>
          <input id="yt-cover-path" placeholder="/opt/synapsMEDIA/.../cover.png" />
        </label>

        <label class="field c-5"><span>Titel</span><input id="yt-title" placeholder="synapsBINAURAL ..." required /></label>
        <label class="field c-2"><span>Privacy</span>
          <select id="yt-privacy"><option value="unlisted">unlisted</option><option value="private">private</option><option value="public">public</option></select>
        </label>
        <label class="field c-2"><span>Category ID</span><input id="yt-category" value="10" /></label>
        <label class="field c-3"><span>Playlist ID (opt.)</span><input id="yt-playlist" placeholder="PL..." /></label>

        <label class="field c-6"><span>Tags (Komma-getrennt)</span><input id="yt-tags" placeholder="deeptechno, binaural, synapsLABS" /></label>
        <label class="field c-4"><span>Publish At (ISO UTC, setzt private)</span><input id="yt-publish-at" placeholder="2027-01-10T18:00:00Z" /></label>
        <label class="chk c-2"><input type="checkbox" id="yt-kids" /> Made for kids</label>

        <label class="field c-4"><span>Brain Product Slug (opt. DB-Link)</span><input id="yt-product-slug" placeholder="synapsbinaural-09" /></label>
        <label class="field c-6"><span>Beschreibung</span><textarea id="yt-desc" placeholder="Tracklist, Infos, Links..."></textarea></label>
        <div class="field c-2" style="justify-content:flex-end;">
          <button type="submit" class="primary">Upload / Publish</button>
        </div>
      </form>
      <div class="meta" id="yt-msg" style="margin-top:6px;"></div>

      <table id="yt-videos-table" style="margin-top:8px;">
        <thead><tr><th>Video</th><th>Titel Edit</th><th>Privacy</th><th>Tags</th><th>Stats (V/L/C)</th><th>Aktionen</th></tr></thead>
        <tbody></tbody>
      </table>
    </section>

    <section class="panel" id="exports-card">
      <div class="panel-head">
        <span class="panel-title">Export Bundles</span>
        <span class="meta" id="exports-meta"></span>
      </div>
      <table id="exports-table"><thead><tr><th>Bundle</th><th>Variante</th><th>LUFS</th><th>Duration</th><th>Audio</th></tr></thead><tbody></tbody></table>
    </section>
  </div>

  <script>
    const esc = s => String(s ?? '').replace(/[&<>"']/g, m => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));
    async function refreshAll() {
      try {
        const [hR, pR, sR, eR] = await Promise.all([
          fetch('/health'), fetch('/api/v1/posts?limit=30'),
          fetch('/api/v1/interactions/summary'), fetch('/api/v1/exports?limit=15'),
        ]);
        const h = await hR.json(), p = await pR.json(), s = await sR.json(), e = await eR.json();
        const led = document.getElementById('api-led');
        const hEl = document.getElementById('kpi-health');
        hEl.textContent = h.db_ok ? 'OK' : 'ERR';
        hEl.className = 'kpi-val ' + (h.db_ok ? 'ok' : 'err');
        led.className = 'led' + (h.db_ok ? '' : ' warn');
        const q = h.queue || {};
        document.getElementById('kpi-queue').textContent = `${q.queued||0} / ${q.processing||0}`;
        const items = p.items || [];
        const tCount = items.reduce((acc, r) => acc + (r.targets||[]).length, 0);
        document.getElementById('kpi-posts').textContent = `${items.length} / ${tCount}`;
        const sumRows = s.items || [];
        const ytViews = sumRows.filter(r => r.channel==='youtube' && r.interaction_type==='view').reduce((a,r)=>a+Number(r.total_value||0),0);
        document.getElementById('kpi-yt-views').textContent = String(Math.round(ytViews));

        const sBody = document.querySelector('#summary-table tbody');
        sBody.innerHTML = sumRows.map(r => `<tr><td><span class="pill">${esc(r.channel)}</span></td><td>${esc(r.interaction_type)}</td><td>${esc(r.total_value)}</td><td>${esc(r.event_count)}</td></tr>`).join('') || '<tr><td colspan="4" class="meta">Keine Daten</td></tr>';

        const pBody = document.querySelector('#posts-table tbody');
        const pRows = [];
        for (const r of items) {
          for (const t of (r.targets||[])) {
            pRows.push(`<tr><td><strong>${esc(r.title||r.brain_product_slug)}</strong><br><span class="meta">${esc(r.brain_product_slug||'')}</span></td><td><span class="pill">${esc(t.channel)}</span></td><td class="meta">${esc(t.external_id||'-')}</td><td><span class="pill">${esc(t.status)}</span></td></tr>`);
          }
        }
        pBody.innerHTML = pRows.join('') || '<tr><td colspan="4" class="meta">Keine Posts</td></tr>';

        const exItems = e.items || []; document.getElementById('exports-meta').textContent = `${e.base||e.base_dir||''} · ${exItems.length} Bundles`;
        const eBody = document.querySelector('#exports-table tbody');
        const eRows = [];
        for (const b of exItems) {
          const meta = b.meta || {};
          const audio = (b.files||[]).find(f => f.endsWith('.mp3')) || '';
          const dl = audio ? `<a href="/api/v1/exports/${encodeURIComponent(b.name)}/${encodeURIComponent(audio)}" download>${esc(audio)}</a>` : '-';
          eRows.push(`<tr><td class="meta">${esc(b.name)}</td><td><span class="pill">${esc(meta.variant||'-')}</span></td><td class="meta">${esc(meta.target_lufs??'-')} LUFS</td><td class="meta">${esc(meta.duration_sec??'-')}s</td><td>${dl}</td></tr>`);
        }
        eBody.innerHTML = eRows.join('') || '<tr><td colspan="5" class="meta">Keine Exports</td></tr>';
      } catch (err) {
        document.getElementById('kpi-health').textContent = 'ERR';
      }
    }

    async function loadMediaCandidates() {
      const sel = document.getElementById('yt-candidate');
      try {
        const r = await fetch('/api/v1/media/candidates');
        const d = await r.json();
        const items = d.items || [];
        sel.innerHTML = '<option value="">-- BINAURAL / Media Kandidaten (' + items.length + ') --</option>' +
          items.map(it => `<option value="${esc(it.path)}">[${esc(it.kind)}] ${esc(it.name)} (${esc(it.size_mb)}MB)</option>`).join('');
      } catch (_) {}
    }
    function onCandidatePick() {
      const v = document.getElementById('yt-candidate').value;
      if (!v) return;
      document.getElementById('yt-file-path').value = v;
      if (!document.getElementById('yt-title').value) {
        const base = v.split('/').pop().split('.').slice(0, -1).join('.') .replace(/[_-]+/g, ' ');
        document.getElementById('yt-title').value = base;
      }
      if (v.toLowerCase().endsWith('.flac')) {
        document.getElementById('yt-msg').textContent = 'Hinweis: FLAC ist Audio-only – bei Upload wird optionaler Cover/Visualizer-Pfad benoetigt (ffmpeg).';
      }
    }

    async function loadYtVideos() {
      const meta = document.getElementById('yt-auth-meta');
      const body = document.querySelector('#yt-videos-table tbody');
      try {
        const [stR, vR] = await Promise.all([fetch('/api/v1/youtube/status'), fetch('/api/v1/youtube/videos?limit=25')]);
        const st = await stR.json(), v = await vR.json();
        meta.textContent = st.authenticated
          ? `Kanal: ${st.channel_title || st.channel_id} · Token OK`
          : `Token fehlt/ungueltig (${st.token_file})`;
        body.innerHTML = (v.items||[]).map(it => `
          <tr>
            <td><a href="${esc(it.url)}" target="_blank" rel="noreferrer">${esc(it.id)}</a><br><span class="meta">${esc(it.duration||'')}</span></td>
            <td><input id="t-${esc(it.id)}" value="${esc(it.title)}" style="width:100%;" /></td>
            <td>
              <select id="p-${esc(it.id)}">
                <option value="private" ${it.privacy_status==='private'?'selected':''}>private</option>
                <option value="unlisted" ${it.privacy_status==='unlisted'?'selected':''}>unlisted</option>
                <option value="public" ${it.privacy_status==='public'?'selected':''}>public</option>
              </select>
            </td>
            <td><input id="g-${esc(it.id)}" value="${esc((it.tags||[]).join(', '))}" style="width:100%;" /></td>
            <td class="meta">${it.views} / ${it.likes} / ${it.comments}</td>
            <td class="row-actions">
              <button type="button" onclick="saveYtVideo('${esc(it.id)}', ${JSON.stringify(it.description||'')}, '${esc(it.category_id||'10')}')">Save</button>
              <button type="button" class="danger" onclick="deleteYtVideo('${esc(it.id)}')">Del</button>
            </td>
          </tr>
        `).join('') || '<tr><td colspan="6" class="meta">Keine Videos</td></tr>';
      } catch (err) {
        meta.textContent = 'YT Fehler: ' + err;
      }
    }

    async function uploadYtVideo(ev) {
      ev.preventDefault();
      const msg = document.getElementById('yt-msg');
      msg.textContent = 'Upload laeuft...';
      const tags = document.getElementById('yt-tags').value.split(',').map(s => s.trim()).filter(Boolean);
      const r = await fetch('/api/v1/youtube/upload', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({
          title: document.getElementById('yt-title').value,
          file_path: document.getElementById('yt-file-path').value,
          cover_path: document.getElementById('yt-cover-path').value || null,
          description: document.getElementById('yt-desc').value,
          tags,
          privacy_status: document.getElementById('yt-privacy').value,
          category_id: document.getElementById('yt-category').value || '10',
          playlist_id: document.getElementById('yt-playlist').value || null,
          publish_at: document.getElementById('yt-publish-at').value || null,
          made_for_kids: document.getElementById('yt-kids').checked,
        }),
      });
      const data = await r.json();
      msg.textContent = r.ok ? `Upload OK: ${data.url || data.id}` : `Fehler: ${data.detail || JSON.stringify(data)}`;
      await Promise.all([loadYtVideos(), refreshAll()]);
    }

    async function saveYtVideo(id, description, categoryId) {
      const title = document.getElementById('t-' + id).value;
      const privacy_status = document.getElementById('p-' + id).value;
      const tags = document.getElementById('g-' + id).value.split(',').map(s => s.trim()).filter(Boolean);
      const r = await fetch('/api/v1/youtube/videos/' + encodeURIComponent(id), {
        method: 'PATCH', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ title, description, tags, privacy_status, category_id: categoryId }),
      });
      document.getElementById('yt-msg').textContent = r.ok ? `Gespeichert: ${id}` : 'Update fehlgeschlagen';
      await loadYtVideos();
    }

    async function deleteYtVideo(id) {
      const r = await fetch('/api/v1/youtube/videos/' + encodeURIComponent(id), {method: 'DELETE'});
      document.getElementById('yt-msg').textContent = r.ok ? `Geloescht: ${id}` : 'Delete fehlgeschlagen';
      await loadYtVideos();
    }

    async function syncYtStats() {
      const r = await fetch('/api/v1/youtube/sync-stats', {method: 'POST'});
      const d = await r.json();
      document.getElementById('yt-msg').textContent = `Stats Sync: ${d.synced_targets || 0} Targets`;
      await Promise.all([refreshAll(), loadYtVideos()]);
    }

    refreshAll();
    loadMediaCandidates();
    loadYtVideos();
  </script>
</body>
</html>"""

@app.get("/health")
def health() -> dict[str, Any]:
    try:
        with psycopg.connect(settings.db_dsn, connect_timeout=3) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        COUNT(*) FILTER (WHERE status = 'queued') AS queued_clips,
                        COUNT(*) FILTER (WHERE status = 'processing') AS active_clips,
                        COUNT(*) FILTER (WHERE status = 'failed') AS failed_clips
                    FROM synaps_media.clip_variants
                    """
                )
                queued, active, failed = cur.fetchone()
        db_ok = True
    except Exception as exc:
        return {"service": "synapsMEDIA", "status": "degraded", "db_ok": False, "error": str(exc)}

    return {
        "service": "synapsMEDIA",
        "status": "ok",
        "port": settings.port,
        "db_ok": db_ok,
        "queue": {"queued": queued, "processing": active, "failed": failed},
    }


@app.post("/api/v1/sync/brain-webhook")
def brain_webhook(
    payload: BrainWebhookPayload,
    x_synaps_signature: str | None = Header(default=None),
) -> dict[str, Any]:
    if settings.brain_webhook_secret and x_synaps_signature != settings.brain_webhook_secret:
        raise HTTPException(status_code=401, detail="Invalid webhook signature")

    ext = payload.asset_file_path.rsplit(".", 1)[-1].lower() if "." in payload.asset_file_path else "bin"

    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id FROM synaps_media.media_assets
                WHERE source_system = %s AND source_ref_id = %s AND file_path = %s
                LIMIT 1
                """,
                (payload.source_system, payload.product_slug, payload.asset_file_path),
            )
            row = cur.fetchone()
            if row:
                asset_id = row[0]
            else:
                cur.execute(
                    """
                    INSERT INTO synaps_media.media_assets
                        (source_system, source_ref_id, storage_tier, file_path, format)
                    VALUES (%s, %s, 'local_rpool', %s, %s)
                    RETURNING id
                    """,
                    (payload.source_system, payload.product_slug, payload.asset_file_path, ext),
                )
                asset_id = cur.fetchone()[0]

            cur.execute(
                """
                SELECT id FROM synaps_media.posts
                WHERE brain_product_slug = %s
                LIMIT 1
                """,
                (payload.product_slug,),
            )
            prow = cur.fetchone()
            if prow:
                post_id = prow[0]
                cur.execute(
                    """
                    UPDATE synaps_media.posts
                    SET title = %s, caption = %s, hashtags = %s, updated_at = now()
                    WHERE id = %s
                    """,
                    (payload.title, payload.caption, payload.hashtags, post_id),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO synaps_media.posts
                        (brain_product_slug, title, caption, hashtags, status)
                    VALUES (%s, %s, %s, %s, 'draft')
                    RETURNING id
                    """,
                    (payload.product_slug, payload.title, payload.caption, payload.hashtags),
                )
                post_id = cur.fetchone()[0]

            clip_ids = []
            for ch in payload.channels:
                variant_key = f"{ch}_hook_15s"
                cur.execute(
                    """
                    SELECT clip_variant_id FROM synaps_media.post_targets
                    WHERE post_id = %s AND channel = %s
                    """,
                    (post_id, ch),
                )
                trow = cur.fetchone()
                if trow and trow[0]:
                    clip_ids.append(str(trow[0]))
                    continue

                cur.execute(
                    """
                    INSERT INTO synaps_media.clip_variants
                        (asset_id, variant_key, target_channel, start_ms, duration_ms, aspect_ratio)
                    VALUES (%s, %s, %s, 0, 15000, 'audio_only')
                    RETURNING id
                    """,
                    (asset_id, variant_key, ch),
                )
                clip_id = cur.fetchone()[0]
                clip_ids.append(str(clip_id))

                mode = "manual" if ch == "bandcamp" else "semi_auto"
                cur.execute(
                    """
                    INSERT INTO synaps_media.post_targets
                        (post_id, clip_variant_id, channel, publish_mode, status)
                    VALUES (%s, %s, %s, %s, 'pending')
                    ON CONFLICT (post_id, channel) DO NOTHING
                    """,
                    (post_id, clip_id, ch, mode),
                )
        conn.commit()

    return {
        "accepted": True,
        "event": payload.event,
        "post_id": str(post_id),
        "asset_id": str(asset_id),
        "queued_clips": clip_ids,
    }

@app.post("/api/v1/clips")
def create_clip(req: ClipRequest) -> dict[str, Any]:
    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO synaps_media.clip_variants
                    (asset_id, variant_key, target_channel, start_ms, duration_ms, aspect_ratio, target_lufs)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, status
                """,
                (
                    req.asset_id,
                    req.variant_key,
                    req.target_channel,
                    req.start_ms,
                    req.duration_ms,
                    req.aspect_ratio,
                    req.target_lufs,
                ),
            )
            clip_id, status = cur.fetchone()
        conn.commit()
    return {"clip_id": str(clip_id), "status": status}


@app.get("/api/v1/posts")
def list_posts(limit: int = 50) -> dict[str, Any]:
    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, brain_product_slug, title, status, scheduled_at, created_at
                FROM synaps_media.posts
                ORDER BY created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            posts = cur.fetchall()
            post_ids = [r[0] for r in posts]
            targets_by_post: dict[str, list[dict[str, Any]]] = {str(pid): [] for pid in post_ids}
            target_count = 0

            if post_ids:
                cur.execute(
                    """
                    SELECT id, post_id, channel, publish_mode, external_id, external_url, status
                    FROM synaps_media.post_targets
                    WHERE post_id = ANY(%s)
                    ORDER BY channel
                    """,
                    (post_ids,),
                )
                for tid, pid, ch, mode, ext_id, ext_url, st in cur.fetchall():
                    target_count += 1
                    targets_by_post[str(pid)].append(
                        {
                            "id": str(tid),
                            "channel": ch,
                            "publish_mode": mode,
                            "external_id": ext_id,
                            "external_url": ext_url,
                            "status": st,
                        }
                    )

    items = [
        {
            "id": str(r[0]),
            "brain_product_slug": r[1],
            "title": r[2],
            "status": r[3],
            "scheduled_at": r[4].isoformat() if r[4] else None,
            "created_at": r[5].isoformat() if r[5] else None,
            "targets": targets_by_post.get(str(r[0]), []),
        }
        for r in posts
    ]
    return {"count": len(items), "target_count": target_count, "items": items}



import os
from pathlib import Path as _Path

@app.get("/api/v1/exports")
def list_exports(limit: int = 30) -> dict[str, Any]:
    base = _Path(os.environ.get("SYNAPS_MEDIA_EXPORT_DIR", "/opt/synapsMEDIA/exports"))
    if not base.exists():
        return {"base": str(base), "items": []}
    items = []
    for entry in sorted(base.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not entry.is_dir():
            continue
        files = sorted(f.name for f in entry.iterdir() if f.is_file())
        meta = {}
        meta_path = entry / "meta.json"
        if meta_path.exists():
            try:
                import json
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        items.append({"name": entry.name, "files": files, "meta": meta})
        if len(items) >= limit:
            break
    return {"base": str(base), "items": items}



@app.get("/api/v1/exports/{bundle_name}/{filename}")
def download_export_file(bundle_name: str, filename: str) -> FileResponse:
    import re as _re
    if not _re.fullmatch(r"[A-Za-z0-9_-]+", bundle_name) or not _re.fullmatch(r"[A-Za-z0-9._-]+", filename):
        raise HTTPException(status_code=400, detail="Invalid bundle or filename")
    if not (filename.endswith(".mp3") or filename == "meta.json"):
        raise HTTPException(status_code=403, detail="File type not allowed")

    base = _Path(os.environ.get("SYNAPS_MEDIA_EXPORT_DIR", "/opt/synapsMEDIA/exports")).resolve()
    target = (base / bundle_name / filename).resolve()
    if not target.is_relative_to(base) or target == base or not target.is_file():
        raise HTTPException(status_code=404, detail="Export file not found")

    media_type = "audio/mpeg" if filename.endswith(".mp3") else "application/json"
    return FileResponse(path=str(target), media_type=media_type, filename=filename)

@app.get("/api/v1/interactions/summary")
def interactions_summary() -> dict[str, Any]:
    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT channel, interaction_type, COALESCE(SUM(value_numeric), 0), COUNT(*)
                FROM synaps_media.interactions
                GROUP BY channel, interaction_type
                ORDER BY channel, interaction_type
                """
            )
            rows = cur.fetchall()
    return {
        "items": [
            {
                "channel": r[0],
                "interaction_type": r[1],
                "total_value": float(r[2]),
                "event_count": int(r[3]),
            }
            for r in rows
        ]
    }


class YouTubeUploadReqV2(BaseModel):
    title: str
    file_path: str
    cover_path: str | None = None
    description: str = ""
    tags: list[str] = []
    privacy_status: str = "unlisted"
    category_id: str = "10"
    playlist_id: str | None = None
    publish_at: str | None = None
    made_for_kids: bool = False
    product_slug: str | None = None


class YouTubeUpdateReqV2(BaseModel):
    title: str
    description: str = ""
    tags: list[str] = []
    privacy_status: str = "unlisted"
    category_id: str = "10"
    made_for_kids: bool = False


def _media_roots() -> list[_Path]:
    return [
        _Path(os.environ.get("SYNAPS_MEDIA_EXPORT_DIR", "/opt/synapsMEDIA/exports")).resolve(),
        _Path("/var/lib/synaps-media").resolve(),
        _Path("/mnt/nfs/musik").resolve(),
    ]


def _allowed_media_file(file_path: str) -> _Path:
    target = _Path(file_path).resolve()
    roots = _media_roots()
    if not any(target == r or r in target.parents for r in roots):
        raise HTTPException(status_code=400, detail="File path outside allowed media roots")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    return target


@app.get("/api/v1/media/candidates")
def media_candidates(limit: int = 80) -> dict[str, Any]:
    exts = {".mp4", ".mkv", ".webm", ".mov", ".flac", ".wav", ".mp3"}
    found: list[dict[str, Any]] = []
    for root in _media_roots():
        if not root.exists():
            continue
        for p in root.rglob("*"):
            if not p.is_file() or p.suffix.lower() not in exts:
                continue
            name_l = p.name.lower()
            if "binaural" in name_l or "export" in str(p).lower() or p.suffix.lower() in {".mp4", ".mkv", ".flac"}:
                st = p.stat()
                found.append({
                    "path": str(p),
                    "name": p.name,
                    "kind": "audio-flac" if p.suffix.lower() == ".flac" else p.suffix.lower().lstrip("."),
                    "size_mb": round(st.st_size / (1024 * 1024), 1),
                    "mtime": st.st_mtime,
                })
    found.sort(key=lambda x: x["mtime"], reverse=True)
    return {"items": found[:limit]}


@app.get("/api/v1/youtube/status")
def youtube_status() -> dict[str, Any]:
    return YouTubeConnector().status()


@app.get("/api/v1/youtube/videos")
def youtube_videos(limit: int = 25) -> dict[str, Any]:
    try:
        return {"items": YouTubeConnector().list_videos(max_results=limit)}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/v1/youtube/upload")
def youtube_upload(req: YouTubeUploadReqV2) -> dict[str, Any]:
    target = _allowed_media_file(req.file_path)
    upload_path = target
    if target.suffix.lower() == ".flac":
        import subprocess
        cover = _allowed_media_file(req.cover_path) if req.cover_path else None
        if cover is None:
            raise HTTPException(status_code=400, detail="FLAC requires cover_path (image) to render MP4 for YouTube")
        remux_dir = _Path("/var/lib/synaps-media/yt_remux")
        remux_dir.mkdir(parents=True, exist_ok=True)
        upload_path = remux_dir / f"{target.stem}.mp4"
        subprocess.run(
            [
                "ffmpeg", "-y", "-loop", "1", "-i", str(cover), "-i", str(target),
                "-c:v", "libx264", "-tune", "stillimage", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "320k", "-shortest", str(upload_path),
            ],
            check=True,
        )
    try:
        uploaded = YouTubeConnector().upload_video(
            file_path=upload_path,
            title=req.title,
            description=req.description,
            tags=req.tags,
            privacy_status=req.privacy_status,
            category_id=req.category_id,
            publish_at=req.publish_at,
            made_for_kids=req.made_for_kids,
            playlist_id=req.playlist_id,
        )
        slug = (req.product_slug or "").strip()
        vid = uploaded.get("id")
        if slug and vid:
            with psycopg.connect(settings.db_dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO synaps_media.posts (brain_product_slug, title)
                        VALUES (%s, %s)
                        ON CONFLICT (brain_product_slug) DO UPDATE
                        SET title = COALESCE(EXCLUDED.title, synaps_media.posts.title)
                        RETURNING id
                        """,
                        (slug, req.title),
                    )
                    post_id = cur.fetchone()[0]
                    cur.execute(
                        """
                        INSERT INTO synaps_media.post_targets (post_id, channel, external_id, status)
                        VALUES (%s, 'youtube', %s, 'sent')
                        ON CONFLICT (post_id, channel) DO UPDATE
                        SET external_id = EXCLUDED.external_id, status = 'sent'
                        """,
                        (post_id, vid),
                    )
                conn.commit()
            uploaded["linked_product_slug"] = slug
        return uploaded
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.patch("/api/v1/youtube/videos/{video_id}")
def youtube_update(video_id: str, req: YouTubeUpdateReqV2) -> dict[str, Any]:
    try:
        return YouTubeConnector().update_video(
            video_id=video_id,
            title=req.title,
            description=req.description,
            tags=req.tags,
            privacy_status=req.privacy_status,
            category_id=req.category_id,
            made_for_kids=req.made_for_kids,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.delete("/api/v1/youtube/videos/{video_id}")
def youtube_delete(video_id: str) -> dict[str, Any]:
    try:
        YouTubeConnector().delete_video(video_id=video_id)
        return {"deleted": True, "id": video_id}
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.post("/api/v1/youtube/sync-stats")
def youtube_sync_stats() -> dict[str, Any]:
    conn_yt = YouTubeConnector()
    synced = 0
    with psycopg.connect(settings.db_dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, external_id FROM synaps_media.post_targets
                WHERE channel = 'youtube' AND external_id IS NOT NULL AND external_id <> ''
                """
            )
            for target_id, ext_id in cur.fetchall():
                for ev in conn_yt.fetch_interactions(ext_id):
                    cur.execute(
                        """
                        INSERT INTO synaps_media.interactions
                            (post_target_id, channel, interaction_type, value_numeric, external_event_id)
                        VALUES (%s, 'youtube', %s, %s, %s)
                        ON CONFLICT (external_event_id) DO UPDATE
                        SET value_numeric = EXCLUDED.value_numeric, captured_at = now()
                        """,
                        (target_id, ev["interaction_type"], ev["value_numeric"], ev["external_event_id"]),
                    )
                synced += 1
        conn.commit()
    return {"synced_targets": synced}
