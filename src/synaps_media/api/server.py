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
  <title>synapsMEDIA · :8101</title>
  <style>
    :root { --bg:#0d1015; --panel:#151a22; --line:#263040; --txt:#e6edf3; --mut:#8b949e; --acc:#4ea1ff; --ok:#3fb950; --warn:#d29922; }
    * { box-sizing:border-box; }
    body { margin:0; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; background:var(--bg); color:var(--txt); }
    header { display:flex; justify-content:space-between; align-items:center; padding:12px 18px; border-bottom:1px solid var(--line); background:var(--panel); }
    h1 { margin:0; font-size:15px; letter-spacing:.04em; }
    .meta { font-size:12px; color:var(--mut); }
    .grid { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:10px; padding:14px 18px 0; }
    .card { background:var(--panel); border:1px solid var(--line); border-radius:6px; padding:10px 12px; }
    .k { font-size:11px; color:var(--mut); text-transform:uppercase; }
    .v { font-size:20px; margin-top:4px; font-weight:700; }
    .ok { color:var(--ok); } .warn { color:var(--warn); }
    .wrap { display:grid; grid-template-columns:1.4fr 1fr; gap:12px; padding:14px 18px 18px; }
    table { width:100%; border-collapse:collapse; font-size:12px; }
    th,td { text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
    th { color:var(--mut); font-weight:600; }
    button { background:#1f2937; color:var(--txt); border:1px solid var(--line); border-radius:4px; padding:5px 10px; cursor:pointer; font-family:inherit; font-size:12px; }
    button:hover { border-color:var(--acc); }
    .pill { display:inline-block; padding:1px 6px; border-radius:999px; font-size:11px; border:1px solid var(--line); }
    @media (max-width:960px) { .grid{grid-template-columns:repeat(2,1fr);} .wrap{grid-template-columns:1fr;} }
  </style>
</head>
<body>
  <header>
    <div><strong>synapsMEDIA</strong> <span class="meta">10.1.1.190:8101 · synaps_media</span></div>
    <div><button onclick="refreshAll()">Refresh</button></div>
  </header>
  <section class="grid">
    <div class="card"><div class="k">DB / API</div><div id="kpi-health" class="v">…</div></div>
    <div class="card"><div class="k">Queued Clips</div><div id="kpi-queued" class="v">…</div></div>
    <div class="card"><div class="k">Posts / Targets</div><div id="kpi-posts" class="v">…</div></div>
    <div class="card"><div class="k">YT Views Total</div><div id="kpi-views" class="v">…</div></div>
  </section>
  <section class="wrap">
    <div class="card">
      <div class="k" style="margin-bottom:8px;">Posts &amp; Kanal-Targets</div>
      <table><thead><tr><th>Titel / Slug</th><th>Kanal</th><th>Ext-ID</th><th>Status</th></tr></thead><tbody id="tbl-posts"></tbody></table>
    </div>
    <div class="card">
      <div class="k" style="margin-bottom:8px;">Interaktionen (Aggregiert)</div>
      <table><thead><tr><th>Kanal</th><th>Typ</th><th>Summe</th><th>Events</th></tr></thead><tbody id="tbl-stats"></tbody></table>
    </div>
  </section>

    <section class="card" id="yt-studio-card" style="grid-column: 1 / -1; margin-top: 16px;">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;">
        <div>
          <h2 style="margin:0;">YouTube Studio</h2>
          <div id="yt-auth-meta" class="meta">Lade Channel-Status...</div>
        </div>
        <div style="display:flex;gap:8px;">
          <button type="button" onclick="syncYtStats()">Stats Sync</button>
          <button type="button" onclick="loadYtData()">Videos Reload</button>
        </div>
      </div>
      <form id="yt-upload-form" onsubmit="uploadYtVideo(event)" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px;margin-top:12px;">
        <input id="yt-title" placeholder="Titel" required />
        <input id="yt-file-path" placeholder="Lokaler Pfad (/opt/synapsMEDIA/exports/...)" required />
        <select id="yt-privacy">
          <option value="unlisted">unlisted</option>
          <option value="private">private</option>
          <option value="public">public</option>
        </select>
        <input id="yt-tags" placeholder="Tags (Komma-getrennt)" />
        <input id="yt-desc" placeholder="Beschreibung" style="grid-column:1 / -2;" />
        <button type="submit">Upload zu YouTube</button>
      </form>
      <div id="yt-msg" class="meta" style="margin-top:8px;"></div>
      <table id="yt-videos-table" style="margin-top:10px;">
        <thead><tr><th>Video</th><th>Privacy</th><th>Views</th><th>Likes</th><th>Comments</th><th>Aktionen</th></tr></thead>
        <tbody></tbody>
      </table>
    </section>
    <section class="card" id="exports-card" style="grid-column: 1 / -1; margin-top: 16px;">
      <h2>Export Bundles</h2>
      <div id="exports-meta" class="meta"></div>
      <table id="exports-table">
        <thead>
          <tr><th>Channel</th><th>Variant</th><th>LUFS</th><th>Duration</th><th>Audio</th></tr>
        </thead>
        <tbody></tbody>
      </table>
    </section>

  <script>
    async function refreshAll() {
      const [hRes, pRes, sRes, eRes] = await Promise.all([
        fetch('/health'), fetch('/api/v1/posts?limit=30'), fetch('/api/v1/interactions/summary'), fetch('/api/v1/exports?limit=15')
      ]);
      const h = await hRes.json();
      const p = await pRes.json();
      const s = await sRes.json();
      const e = await eRes.json();

      const hEl = document.getElementById('kpi-health');
      hEl.textContent = h.status.toUpperCase();
      hEl.className = 'v ' + (h.db_ok ? 'ok' : 'warn');
      document.getElementById('kpi-queued').textContent = `${h.queue?.queued ?? 0} / ${h.queue?.processing ?? 0}`;
      document.getElementById('kpi-posts').textContent = `${p.count ?? 0} / ${p.target_count ?? 0}`;

      let views = 0;
      const stBody = document.getElementById('tbl-stats');
      stBody.innerHTML = '';
      for (const row of (s.items || [])) {
        if (row.channel === 'youtube' && row.interaction_type === 'view') views += Number(row.total_value || 0);
        stBody.innerHTML += `<tr><td>${row.channel}</td><td>${row.interaction_type}</td><td>${row.total_value}</td><td>${row.event_count}</td></tr>`;
      }
      document.getElementById('kpi-views').textContent = views.toLocaleString('de-DE');

      const pBody = document.getElementById('tbl-posts');
      pBody.innerHTML = '';
      for (const item of (p.items || [])) {
        const targets = item.targets && item.targets.length ? item.targets : [{channel:'-', external_id:'-', status:item.status}];
        for (const t of targets) {
          pBody.innerHTML += `<tr>
            <td><strong>${item.title}</strong><br><span class="meta">${item.brain_product_slug || ''}</span></td>
            <td><span class="pill">${t.channel}</span></td>
            <td>${t.external_id || '-'}</td>
            <td>${t.status}</td>
          </tr>`;
        }
      }
      const exMeta = document.getElementById('exports-meta');
      const exBody = document.querySelector('#exports-table tbody');
      if (exMeta && exBody && e && Array.isArray(e.items)) {
        exMeta.textContent = `${e.base} · ${e.items.length} Bundles`;
        exBody.innerHTML = e.items.map(it => {
          const m = it.meta || {};
          const ch = m.target_channel || '-';
          const vk = m.variant_key || it.name;
          const lufs = m.target_lufs != null ? `${m.target_lufs} LUFS` : '-';
          const dur = m.duration_ms != null ? `${Math.round(m.duration_ms / 1000)}s` : '-';
          const audio = m.audio_file || (it.files || []).find(f => f.endsWith('.mp3')) || '';
          const audioCell = audio
            ? `<a href="/api/v1/exports/${encodeURIComponent(it.name)}/${encodeURIComponent(audio)}" download><span class="meta">${audio}</span></a>`
            : '<span class="meta">-</span>';
          return `<tr><td><span class="pill">${ch}</span></td><td>${vk}</td><td>${lufs}</td><td>${dur}</td><td>${audioCell}</td></tr>`;
        }).join('');
      }
    }
    refreshAll();
    setInterval(refreshAll, 15000);
  
async function loadYtData() {
  const meta = document.getElementById('yt-auth-meta');
  const body = document.querySelector('#yt-videos-table tbody');
  if (!meta || !body) return;
  try {
    const [stR, vR] = await Promise.all([
      fetch('/api/v1/youtube/status'),
      fetch('/api/v1/youtube/videos?limit=25'),
    ]);
    const st = await stR.json();
    const v = await vR.json();
    meta.textContent = st.authenticated
      ? `Kanal: ${st.channel_title || st.channel_id} · Token OK`
      : `Token fehlt/ungueltig (${st.token_file})`;
    body.innerHTML = (v.items || []).map(it => `
      <tr>
        <td><a href="${it.url}" target="_blank" rel="noreferrer">${it.title}</a><br><span class="meta">${it.id}</span></td>
        <td>
          <select id="priv-${it.id}">
            <option value="private" ${it.privacy_status==='private'?'selected':''}>private</option>
            <option value="unlisted" ${it.privacy_status==='unlisted'?'selected':''}>unlisted</option>
            <option value="public" ${it.privacy_status==='public'?'selected':''}>public</option>
          </select>
        </td>
        <td>${it.views}</td><td>${it.likes}</td><td>${it.comments}</td>
        <td style="display:flex;gap:6px;">
          <button type="button" onclick="saveYtVideo('${it.id}', ${JSON.stringify(it.title)}, ${JSON.stringify(it.description || '')})">Save</button>
          <button type="button" onclick="deleteYtVideo('${it.id}')">Del</button>
        </td>
      </tr>
    `).join('');
  } catch (err) {
    meta.textContent = 'YouTube API Fehler: ' + err;
  }
}
async function uploadYtVideo(ev) {
  ev.preventDefault();
  const msg = document.getElementById('yt-msg');
  msg.textContent = 'Upload laeuft...';
  const tags = document.getElementById('yt-tags').value.split(',').map(s => s.trim()).filter(Boolean);
  const r = await fetch('/api/v1/youtube/upload', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      title: document.getElementById('yt-title').value,
      file_path: document.getElementById('yt-file-path').value,
      privacy_status: document.getElementById('yt-privacy').value,
      description: document.getElementById('yt-desc').value,
      tags,
    }),
  });
  const data = await r.json();
  msg.textContent = r.ok ? `Upload OK: ${data.url || data.id}` : `Fehler: ${data.detail || JSON.stringify(data)}`;
  await loadYtData();
}
async function saveYtVideo(id, title, description) {
  const privacy_status = document.getElementById('priv-' + id).value;
  const r = await fetch('/api/v1/youtube/videos/' + encodeURIComponent(id), {
    method: 'PATCH',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({title, description, privacy_status}),
  });
  document.getElementById('yt-msg').textContent = r.ok ? `Gespeichert: ${id}` : 'Update fehlgeschlagen';
  await loadYtData();
}
async function deleteYtVideo(id) {
  const r = await fetch('/api/v1/youtube/videos/' + encodeURIComponent(id), {method: 'DELETE'});
  document.getElementById('yt-msg').textContent = r.ok ? `Geloescht: ${id}` : 'Delete fehlgeschlagen';
  await loadYtData();
}
async function syncYtStats() {
  const r = await fetch('/api/v1/youtube/sync-stats', {method: 'POST'});
  const d = await r.json();
  document.getElementById('yt-msg').textContent = `Stats Sync: ${d.synced_targets || 0} Targets`;
  await Promise.all([refresh(), loadYtData()]);
}

loadYtData();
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


class YouTubeUploadReq(BaseModel):
    title: str
    file_path: str
    description: str = ""
    tags: list[str] = []
    privacy_status: str = "unlisted"
    category_id: str = "10"


class YouTubeUpdateReq(BaseModel):
    title: str
    description: str = ""
    tags: list[str] = []
    privacy_status: str = "unlisted"
    category_id: str = "10"


def _allowed_yt_file(file_path: str) -> _Path:
    target = _Path(file_path).resolve()
    roots = [
        _Path(os.environ.get("SYNAPS_MEDIA_EXPORT_DIR", "/opt/synapsMEDIA/exports")).resolve(),
        _Path("/var/lib/synaps-media").resolve(),
        _Path("/mnt/nfs/musik").resolve(),
    ]
    if not any(target == r or r in target.parents for r in roots):
        raise HTTPException(status_code=400, detail="File path outside allowed media roots")
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    return target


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
def youtube_upload(req: YouTubeUploadReq) -> dict[str, Any]:
    target = _allowed_yt_file(req.file_path)
    try:
        return YouTubeConnector().upload_video(
            file_path=target,
            title=req.title,
            description=req.description,
            tags=req.tags,
            privacy_status=req.privacy_status,
            category_id=req.category_id,
        )
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.patch("/api/v1/youtube/videos/{video_id}")
def youtube_update(video_id: str, req: YouTubeUpdateReq) -> dict[str, Any]:
    try:
        return YouTubeConnector().update_video(
            video_id=video_id,
            title=req.title,
            description=req.description,
            tags=req.tags,
            privacy_status=req.privacy_status,
            category_id=req.category_id,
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
