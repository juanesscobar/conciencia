"""Unified Workspace Hub page (Update 4.1) — single-file, no build step, no external assets.

Information architecture: Home · Workspace · Context · Intelligence · Mission Control · Connect.
Essential Mode / Operator Mode share the same API; light/dark theme; es/en/pt; Ctrl+K palette.
Design tokens mirror `conciencia-software` controlplane-web (`--background-deep`, `--brand-violet`, ...).
"""

PAGE = r"""<!doctype html>
<html lang="es" data-theme="dark">
<head>
<meta charset="utf-8">
<title>Conciencia · Workspace Hub</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{
 --background-deep:#080a12; --background:#0b0e19; --surface:#101426; --surface-raised:#171b33;
 --border-subtle:#242944; --border-strong:#3d456d;
 --text-primary:#c9d1ff; --text-secondary:#969fc7; --text-muted:#697398;
 --brand-violet:#7c6cff; --brand-violet-hover:#9689ff; --signal-cyan:#66d9e8; --signal-lilac:#c1b7ff;
 --success:#71d6a0; --warning:#e3b866; --danger:#ed7182;
 --radius:8px; --radius-lg:12px; --dur:180ms;
}
[data-theme="light"]{
 --background-deep:#f6f7fb; --background:#ffffff; --surface:#f2f4fa; --surface-raised:#e9ecf6;
 --border-subtle:#d5daea; --border-strong:#b9c1d8;
 --text-primary:#141a33; --text-secondary:#414a70; --text-muted:#6b7391;
 --brand-violet:#5b48e0; --brand-violet-hover:#4433c7; --signal-cyan:#0e7f92; --signal-lilac:#4a3fc0;
 --success:#1f8f5f; --warning:#9a6b12; --danger:#c23a4e;
}
*{box-sizing:border-box}
body{margin:0;font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;background:var(--background);color:var(--text-primary);font-size:14px;line-height:1.45}
a{color:var(--signal-cyan)}
.topbar{display:flex;align-items:center;gap:12px;padding:10px 16px;border-bottom:1px solid var(--border-subtle);position:sticky;top:0;background:var(--background-deep);z-index:20;flex-wrap:wrap}
.brand{font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--signal-lilac);font-size:13px;display:flex;align-items:center;gap:8px}
.brand i{width:10px;height:10px;border-radius:3px;background:linear-gradient(135deg,var(--brand-violet),var(--signal-cyan));display:inline-block}
.badge{font-size:11px;border:1px solid var(--border-strong);border-radius:999px;padding:2px 8px;color:var(--text-secondary)}
.badge.ok{color:var(--success);border-color:var(--success)}
.kbtn{flex:1;min-width:180px;max-width:420px;display:flex;align-items:center;gap:8px;background:var(--surface);border:1px solid var(--border-subtle);border-radius:var(--radius);padding:6px 10px;color:var(--text-muted);cursor:pointer;font-size:13px}
.kbtn kbd{margin-left:auto;border:1px solid var(--border-subtle);border-radius:4px;padding:0 5px;font-size:11px}
select,.icon-btn{background:var(--surface);color:var(--text-secondary);border:1px solid var(--border-subtle);border-radius:var(--radius);padding:5px 8px;font-size:12px;cursor:pointer}
.layout{display:grid;grid-template-columns:220px 1fr;min-height:calc(100vh - 52px)}
@media (max-width:820px){.layout{grid-template-columns:1fr} .side{display:flex;overflow-x:auto;border-right:none;border-bottom:1px solid var(--border-subtle)} .side a{border-left:none;border-bottom:2px solid transparent;padding:10px 12px;white-space:nowrap} .side a.active{border-bottom-color:var(--brand-violet)}}
.side{border-right:1px solid var(--border-subtle);padding:12px 8px;background:var(--background-deep);display:flex;flex-direction:column;gap:2px}
.side a{display:flex;align-items:center;gap:8px;padding:9px 12px;border-radius:var(--radius);color:var(--text-secondary);text-decoration:none;border-left:2px solid transparent;font-size:13px}
.side a.active{background:var(--surface);color:var(--text-primary);border-left-color:var(--brand-violet)}
.side .sec-label{font-size:10px;text-transform:uppercase;letter-spacing:.12em;color:var(--text-muted);padding:12px 12px 4px}
main{padding:20px 22px;max-width:1180px}
h1{font-size:20px;margin:0 0 4px} h2{font-size:14px;margin:18px 0 8px;color:var(--text-secondary);text-transform:uppercase;letter-spacing:.08em}
.sub{color:var(--text-muted);font-size:13px;margin-bottom:14px}
.grid{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(240px,1fr))}
.card{background:var(--surface);border:1px solid var(--border-subtle);border-radius:var(--radius-lg);padding:14px}
.card.raised{background:var(--surface-raised)}
.card h3{margin:0 0 4px;font-size:14px;font-weight:600}
.card .k{font-size:24px;font-weight:700;color:var(--signal-lilac)}
.card .m{color:var(--text-muted);font-size:12px}
.pill{display:inline-block;font-size:11px;border-radius:999px;padding:1px 8px;border:1px solid var(--border-subtle);color:var(--text-secondary)}
.pill.good{color:var(--success);border-color:var(--success)} .pill.warn{color:var(--warning);border-color:var(--warning)} .pill.bad{color:var(--danger);border-color:var(--danger)}
.list{display:flex;flex-direction:column;gap:8px}
.row{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border:1px solid var(--border-subtle);border-radius:var(--radius);background:var(--surface)}
.row .grow{flex:1;min-width:0}
.row .t{font-weight:600} .row .d{color:var(--text-muted);font-size:12px;overflow-wrap:anywhere}
.empty{color:var(--text-muted);font-style:italic;padding:10px 0}
.btn{background:var(--brand-violet);border:none;color:#0a0a18;font-weight:600;padding:7px 12px;border-radius:var(--radius);cursor:pointer;font-size:13px}
.btn.ghost{background:transparent;border:1px solid var(--border-strong);color:var(--text-secondary);font-weight:500}
.btn:hover{background:var(--brand-violet-hover)}
.qa{display:flex;flex-wrap:wrap;gap:8px}
.qa code{background:var(--surface-raised);border:1px solid var(--border-subtle);border-radius:var(--radius);padding:5px 9px;color:var(--signal-cyan);font-size:12px}
.diag{display:flex;align-items:center;gap:10px;padding:8px 0;border-bottom:1px solid var(--border-subtle)}
.view{display:none} .view.active{display:block}
.palette{position:fixed;inset:0;background:rgba(4,6,12,.6);display:none;align-items:flex-start;justify-content:center;padding-top:12vh;z-index:50}
.palette.open{display:flex}
.palette .box{width:min(560px,92vw);background:var(--surface);border:1px solid var(--border-strong);border-radius:var(--radius-lg);padding:10px;box-shadow:0 20px 60px rgba(0,0,0,.45)}
.palette input{width:100%;background:var(--background);border:1px solid var(--border-subtle);border-radius:var(--radius);padding:10px;color:var(--text-primary);font-size:14px;outline:none}
.palette .res{max-height:50vh;overflow:auto;margin-top:8px}
.palette .res a{display:block;padding:8px 10px;border-radius:var(--radius);color:var(--text-secondary);text-decoration:none;cursor:pointer}
.palette .res a.sel,.palette .res a:hover{background:var(--surface-raised);color:var(--text-primary)}
.tag{font-size:11px;color:var(--text-muted);text-transform:uppercase;letter-spacing:.08em}
table{width:100%;border-collapse:collapse;font-size:13px}
th{text-align:left;padding:6px;border-bottom:1px solid var(--border-subtle);color:var(--signal-lilac);font-weight:600}
td{padding:6px;border-bottom:1px solid var(--border-subtle);vertical-align:top;overflow-wrap:anywhere}
.hide-op{display:none}
body.operator .hide-op{display:block}
body.operator .hide-op.inline{display:inline-block}
body.essencial .op-only{display:none}
.login{max-width:520px;margin:12vh auto;padding:22px}
.login input{width:100%;padding:10px;margin:8px 0;background:var(--surface);border:1px solid var(--border-subtle);border-radius:var(--radius);color:var(--text-primary)}
.toast{position:fixed;bottom:16px;right:16px;background:var(--surface-raised);border:1px solid var(--border-strong);padding:10px 14px;border-radius:var(--radius);display:none;z-index:60}
:focus-visible{outline:2px solid var(--signal-cyan);outline-offset:2px}
</style></head><body class="essencial">
<div class="topbar">
 <span class="brand"><i></i> conciencia</span>
 <span class="badge" id="modeBadge">Local · Essential</span>
 <span class="badge" id="syncBadge">sync —</span>
 <span class="badge" id="backupBadge">backup —</span>
 <button class="kbtn" id="kbtn" aria-label="Search"><span data-i18n="search">Buscar</span><kbd>Ctrl K</kbd></button>
 <button class="icon-btn" id="logoutBtn" aria-label="Logout" data-i18n="logout">Salir</button>
 <select id="lang" aria-label="Language"><option value="es">ES</option><option value="en">EN</option><option value="pt">PT</option></select>
 <button class="icon-btn" id="modeBtn" aria-label="Mode">Essential</button>
 <button class="icon-btn" id="themeBtn" aria-label="Theme">◐</button>
</div>
<div class="layout">
 <aside class="side" id="side"></aside>
 <main>
  <div id="login" class="login card" style="display:none">
   <h1 data-i18n="login_title">Conectar al Workspace Hub</h1>
   <p class="sub" data-i18n="login_sub">Ingresá un token de staging (o local). Se guarda solo en este navegador.</p>
   <input id="token" type="password" autocomplete="off" placeholder="Bearer token">
   <button class="btn" id="loginBtn" data-i18n="connect">Conectar</button>
   <span id="loginErr" style="color:var(--danger);font-size:12px"></span>
  </div>
  <div id="app" style="display:none">
   <div class="view" id="v-home"></div>
   <div class="view" id="v-workspace"></div>
   <div class="view" id="v-context"></div>
   <div class="view" id="v-intelligence"></div>
   <div class="view" id="v-mission"></div>
   <div class="view" id="v-connect"></div>
  </div>
 </main>
</div>
<div class="palette" id="palette"><div class="box"><input id="pinput" placeholder="Buscar secciones, proyectos, misiones..."><div class="res" id="pres"></div></div></div>
<div class="toast" id="toast"></div>
<script>
const I18N = {
 es:{search:"Buscar",login_title:"Conectar al Workspace Hub",login_sub:"Ingresá un token de staging (o local). Se guarda solo en este navegador.",connect:"Conectar",
  home:"Home",workspace:"Workspace",context:"Context",intelligence:"Intelligence",mission:"Mission Control",connect:"Connect",
  continuity:"Continuidad",quick:"Acciones rápidas",diagnostics:"Diagnósticos",activity:"Actividad reciente",missions:"Misiones",deliverables:"Entregables",
  workspaces:"Workspaces",vault:"Context Vault",devices:"Dispositivos",scheduler:"Scheduler",backup:"Backup & Recovery",security:"Security & Activity",
  empty:"sin datos todavía",planned:"Planeadas",completed:"Completadas",audits:"Auditorías recientes",recs:"Recomendaciones",connections:"Conexiones",
  none_token:"Ingresá un token para ver el Hub.",operator:"Operator",essential:"Essential",logout:"Salir",logout_ok:"Sesión cerrada",net_error:"Sin conexión con el Hub",unauth:"token inválido o revocado"},
 en:{search:"Search",login_title:"Connect to the Workspace Hub",login_sub:"Enter a staging (or local) token. Stored only in this browser.",connect:"Connect",
  home:"Home",workspace:"Workspace",context:"Context",intelligence:"Intelligence",mission:"Mission Control",connect:"Connect",
  continuity:"Continuity",quick:"Quick actions",diagnostics:"Diagnostics",activity:"Recent activity",missions:"Missions",deliverables:"Deliverables",
  workspaces:"Workspaces",vault:"Context Vault",devices:"Devices",scheduler:"Scheduler",backup:"Backup & Recovery",security:"Security & Activity",
  empty:"no data yet",planned:"Planned",completed:"Completed",audits:"Recent audits",recs:"Recommendations",connections:"Connections",
  none_token:"Enter a token to view the Hub.",operator:"Operator",essential:"Essential",logout:"Sign out",logout_ok:"Signed out",net_error:"Cannot reach the Hub",unauth:"invalid or revoked token"},
 pt:{search:"Buscar",login_title:"Conectar ao Workspace Hub",login_sub:"Informe um token de staging (ou local). Salvo apenas neste navegador.",connect:"Conectar",
  home:"Home",workspace:"Workspace",context:"Context",intelligence:"Intelligence",mission:"Mission Control",connect:"Connect",
  continuity:"Continuidade",quick:"Ações rápidas",diagnostics:"Diagnósticos",activity:"Atividade recente",missions:"Missões",deliverables:"Entregáveis",
  workspaces:"Workspaces",vault:"Context Vault",devices:"Dispositivos",scheduler:"Scheduler",backup:"Backup & Recovery",security:"Security & Activity",
  empty:"sem dados ainda",planned:"Planejadas",completed:"Concluídas",audits:"Auditorias recentes",recs:"Recomendações",connections:"Conexões",
  none_token:"Informe um token para ver o Hub.",operator:"Operator",essential:"Essential",logout:"Sair",logout_ok:"Sessão encerrada",net_error:"Sem conexão com o Hub",unauth:"token inválido ou revogado"}
};
const VIEWS = ["home","workspace","context","intelligence","mission","connect"];
const LIVE = ["local","local-only","loopback","ok","completed","ready","healthy","active"];
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const t = (k) => (I18N[localStorage.getItem("hub_lang") || "es"] || I18N.es)[k] || k;
let DATA = null, state = { view: "home", mode: localStorage.getItem("hub_mode") || "essencial" };


function tok(){ return sessionStorage.getItem("hub_token") || ""; }
function toast(msg){ const el=$("toast"); el.textContent=msg; el.style.display="block"; setTimeout(()=>el.style.display="none", 2200); }
function pill(v){ const s=String(v??"");
  if(!s) return '<span class="pill">—</span>';
  const low=s.toLowerCase(); const cls = LIVE.some(x=>low.includes(x)) ? "good" : (/(fail|error|revoked|paused|blocked|degraded)/.test(low) ? "bad" : (/(draft|planned|waiting|never|starting)/.test(low) ? "warn" : ""));
  return '<span class="pill '+cls+'">'+esc(s)+'</span>'; }
function fmtDate(ts){ if(!ts) return "—"; try{ return new Date(ts).toLocaleString(); }catch(e){ return ts; } }
function table(rows, cols, labels){ if(!rows || !rows.length) return '<div class="empty">'+t("empty")+'</div>';
  const hs = labels || cols;
  return '<table><tr>'+hs.map(h=>'<th>'+esc(h)+'</th>').join('')+'</tr>'+rows.map(r=>'<tr>'+cols.map(c=>'<td>'+ (c==='status'||c==='state'||c==='policy' ? pill(r[c]) : esc(r[c] ?? '—')) +'</td>').join('')+'</tr>').join('')+'</table>'; }

function renderSide(){
  const items = VIEWS.map(v => '<a href="#'+v+'" data-view="'+v+'" class="'+(state.view===v?'active':'')+'">'+esc(t(v))+'</a>').join('');
  $("side").innerHTML = '<div class="sec-label">'+esc(t("workspace")==="Workspace"?"NAV":"NAV")+'</div>'+items;
  document.querySelectorAll("#side a").forEach(a=>a.addEventListener("click",(e)=>{e.preventDefault(); go(a.dataset.view);}));
}
function go(view){ state.view = view; if(!VIEWS.includes(view)) state.view="home";
  document.querySelectorAll(".view").forEach(v=>v.classList.remove("active"));
  $("v-"+state.view).classList.add("active");
  renderSide(); history.replaceState(null,"","#"+state.view); }
function qa(actions){ return '<div class="qa">'+actions.map(a=>'<code>'+esc(a)+'</code>').join('')+'</div>'; }

function render(){
  if(!DATA) return;
  const d = DATA, st = d.state || {}, bk = d.backups || {}, sy = d.sync || {}, cn = d.connect || {};
  $("modeBadge").textContent = (state.mode==="operator"?"Operator":"Essential") + " · " + (cn.remote && cn.remote!=="not_available" ? "connected" : "local");
  $("syncBadge").textContent = "sync " + (sy.state || "never") + (sy.last_sync_at ? " · " + fmtDate(sy.last_sync_at) : "");
  $("backupBadge").textContent = "backup " + (bk.count || 0);
  $("modeBtn").textContent = state.mode==="operator" ? t("operator") : t("essential");

  // HOME
  $("v-home").innerHTML = '<h1>'+esc(t("home"))+'</h1><div class="sub">'+esc(d.current_project?.name || "Global workspace")+' · '+esc(fmtDate(d.generated_at))+'</div>'
   + '<h2>'+esc(t("continuity"))+'</h2><div class="grid">'
   + '<div class="card raised"><div class="tag">Backup</div><div class="k">'+(bk.count||0)+'</div><div class="m">'+(bk.latest? esc(bk.latest.id)+' · '+(bk.latest.encrypted?'cifrado':'sin cifrar')+' · '+(bk.latest.portable?'portable':'local') : t("empty"))+'</div></div>'
   + '<div class="card raised"><div class="tag">Sync</div><div class="k">'+esc(sy.state||"never")+'</div><div class="m">'+esc(sy.last_sync_at?fmtDate(sy.last_sync_at):(cn.remote||"not_available"))+'</div></div>'
   + '<div class="card raised"><div class="tag">'+esc(t("devices"))+'</div><div class="k">'+(d.devices_count||0)+'</div><div class="m">'+((d.devices||[]).map(x=>esc(x.name||x.fingerprint||"device")).join(", ")||t("empty"))+'</div></div>'
   + '<div class="card raised"><div class="tag">Artifacts</div><div class="k">'+(st.artifacts||0)+'</div><div class="m">roots '+(st.roots||0)+' · packs '+(d.context_packs||0)+'</div></div>'
   + '</div>'
   + '<h2>'+esc(t("quick"))+'</h2><div class="card">'+qa(["conciencia workspace scan","conciencia workspace audit","conciencia backup create --portable --encrypt","conciencia home --json","conciencia sync preview"])+'</div>'
   + '<h2>'+esc(t("diagnostics"))+'</h2><div class="card">'+((d.diagnostics||[]).length? d.diagnostics.map(x=>'<div class="diag"><span>'+pill(x.state)+'</span><span>'+esc(x.root)+'</span></div>').join('') : '<div class="empty">'+esc(t("empty"))+'</div>')+'</div>'
   + '<h2>'+esc(t("activity"))+'</h2><div class="list">'+((d.recent_changes||[]).length? d.recent_changes.slice(0,6).map(c=>'<div class="row"><div class="grow"><div class="t">'+esc(c.rel_path||c.path)+'</div><div class="d">'+esc(fmtDate(c.mtime))+'</div></div></div>').join('') : '<div class="empty">'+esc(t("empty"))+'</div>')+'</div>'
   + '<h2>'+esc(t("missions"))+'</h2><div class="grid"><div class="card"><div class="tag">'+esc(t("planned"))+'</div><div class="k">'+(d.missions_planned||[]).length+'</div></div><div class="card"><div class="tag">'+esc(t("completed"))+'</div><div class="k">'+(d.missions_completed||[]).length+'</div></div></div>';

  // WORKSPACE
  $("v-workspace").innerHTML = '<h1>'+esc(t("workspace"))+'</h1><div class="sub">'+esc(t("workspaces"))+' · policy local-only por defecto</div>'
   + '<div class="grid">'+((d.workspaces||[]).map(w=>'<div class="card"><h3>'+esc(w.label)+'</h3><div class="m">'+esc(w.uid||"—")+' · '+(w.artifacts??0)+' artifacts</div><div style="margin-top:8px">'+pill(w.policy||"local-only")+'</div></div>').join("")||'<div class="empty">'+esc(t("empty"))+'</div>')+'</div>'
   + '<h2>'+esc(t("activity"))+'</h2><div class="list">'+((d.recent_changes||[]).slice(0,8).map(c=>'<div class="row"><div class="grow"><div class="t">'+esc(c.rel_path||c.path)+'</div><div class="d">'+esc(fmtDate(c.mtime))+'</div></div></div>').join("")||'<div class="empty">'+esc(t("empty"))+'</div>')+'</div>';

  // CONTEXT (Context Vault — visual cards)
  $("v-context").innerHTML = '<h1>'+esc(t("context"))+'</h1><div class="sub">'+esc(t("vault"))+' · '+esc(t("context_packs")||"Context Packs")+': '+(d.context_packs||0)+'</div>'
   + '<div class="grid">'+(((d.context_packs_list||[]).map(p=>'<div class="card raised"><h3>'+esc(p.title||p.id)+'</h3><div class="m">'+esc(p.id)+'</div><div class="m">'+esc(fmtDate(p.created_at))+'</div></div>').join(""))||'<div class="empty">'+esc(t("empty"))+'</div>')+'</div>';

  // INTELLIGENCE
  $("v-intelligence").innerHTML = '<h1>'+esc(t("intelligence"))+'</h1><div class="sub">'+esc(t("audits"))+' · '+esc(t("recs"))+'</div>'
   + '<h2>'+esc(t("audits"))+'</h2><div class="list">'+((d.recent_audits||[]).length? d.recent_audits.map(a=>'<div class="row"><div class="grow"><div class="t">'+esc(a.ref)+' '+esc(a.name)+'</div><div class="d">'+esc(a.status)+' · '+esc(fmtDate(a.created_at))+'</div></div>'+pill(a.status)+'</div>').join("") : '<div class="empty">'+esc(t("empty"))+'</div>')+'</div>'
   + '<h2>'+esc(t("deliverables"))+'</h2><div class="list">'+((d.recent_deliverables||[]).length? d.recent_deliverables.map(x=>'<div class="row"><div class="grow"><div class="t">'+esc(x.title)+'</div><div class="d">'+esc(x.type)+' · '+esc(x.status)+' · ext '+esc(x.external_id||"—")+'</div></div></div>').join("") : '<div class="empty">'+esc(t("empty"))+'</div>')+'</div>'
   + '<h2>'+esc(t("recs"))+'</h2><div class="card">'+((d.recommended_actions||[]).length? (d.recommended_actions||[]).map(r=>'<div class="diag"><span>'+esc(r.action)+'</span></div>').join("") : '<div class="empty">'+esc(t("empty"))+'</div>')+'</div>';

  // MISSION CONTROL
  $("v-mission").innerHTML = '<h1>'+esc(t("mission"))+'</h1><div class="sub">'+esc(t("missions"))+' · runs · deliverables</div>'
   + '<h2>'+esc(t("planned"))+'</h2>'+table(d.missions_planned, ["ref","name","status","type"])
   + '<h2>'+esc(t("completed"))+'</h2>'+table(d.missions_completed, ["ref","name","status","type"])
   + '<h2>'+esc(t("deliverables"))+'</h2>'+table(d.recent_deliverables, ["title","type","status","external_id"]);

  // CONNECT
  $("v-connect").innerHTML = '<h1>'+esc(t("connect"))+'</h1><div class="sub">local-only por defecto · remote: '+esc(cn.remote||"not_available")+'</div>'
   + '<h2>'+esc(t("devices"))+'</h2>'+( (d.devices||[]).length? table(d.devices, ["name","fingerprint","created_at","revoked_at"]) : '<div class="card"><div class="empty">'+esc(t("empty"))+' · <code>conciencia connect devices</code></div></div>')
   + '<h2>'+esc(t("backup"))+'</h2><div class="card"><div>count='+(bk.count||0)+' · '+(bk.latest? 'latest '+esc(bk.latest.id)+' ('+(bk.latest.encrypted?'cifrado':'sin cifrar')+')':'—')+'</div></div>'
   + '<h2>'+esc(t("scheduler"))+'</h2>'+((d.schedules||[]).length? table(d.schedules, ["kind","ref","next_run_at","paused"]) : '<div class="empty">'+esc(t("empty"))+'</div>')
   + '<h2>'+esc(t("connections"))+'</h2>'+((d.connections||[]).length? table(d.connections, ["name","type","status"]) : '<div class="empty">'+esc(t("empty"))+'</div>')
   + '<div class="op-only"><h2>'+esc(t("security"))+'</h2>'+((d.audit||[]).length? table(d.audit, ["ts","token","tool","status","duration_ms"]) : '<div class="empty">'+esc(t("empty"))+'</div>')+'</div>';
}

function buildPalette(){
  const items = [
    {t:t("home"),v:"home"},{t:t("workspace"),v:"workspace"},{t:t("context"),v:"context"},{t:t("intelligence"),v:"intelligence"},{t:t("mission"),v:"mission"},{t:t("connect"),v:"connect"},
    {t:"conciencia workspace audit",cmd:"conciencia workspace audit"},{t:"conciencia backup create --portable --encrypt",cmd:"conciencia backup create --portable --encrypt"},
    {t:"conciencia sync preview",cmd:"conciencia sync preview"},{t:"conciencia home --json",cmd:"conciencia home --json"}
  ];
  const d = DATA || {};
  (d.workspaces||[]).forEach(w=>items.push({t:w.label, v:"workspace"}));
  (d.missions_completed||[]).concat(d.missions_planned||[]).forEach(m=>items.push({t:(m.ref||"")+" "+m.name, v:"mission"}));
  (d.recent_deliverables||[]).forEach(x=>items.push({t:x.title, v:"intelligence"}));
  return items;
}
function openPalette(){ $("palette").classList.add("open"); $("pinput").value=""; filterPalette(""); setTimeout(()=>$("pinput").focus(),20); }
function closePalette(){ $("palette").classList.remove("open"); }
function filterPalette(q){
  q=(q||"").toLowerCase(); const items = buildPalette().filter(i=>i.t.toLowerCase().includes(q) || (i.cmd||"").toLowerCase().includes(q));
  $("pres").innerHTML = items.length? items.map(i=>'<a data-v="'+esc(i.v||"")+'" data-cmd="'+esc(i.cmd||"")+'">'+esc((i.cmd? '⌘ ' : '→ ')+i.t)+'</a>').join("") : '<div class="empty">'+esc(t("empty"))+'</div>';
  $("pres").querySelectorAll("a").forEach(a=>a.addEventListener("click",()=>{ if(a.dataset.cmd){ navigator.clipboard && navigator.clipboard.writeText(a.dataset.cmd).then(()=>toast("copiado: "+a.dataset.cmd)).catch(()=>{}); }
    if(a.dataset.v) go(a.dataset.v); closePalette(); }));
}
function applyLang(){ document.documentElement.lang = localStorage.getItem("hub_lang")||"es"; }
function applyMode(){ document.body.className = state.mode; $("modeBtn").textContent = state.mode==="operator"? t("operator"): t("essential"); }
async function api(path){
  let r;
  try { r = await fetch(path, {headers:{"Authorization":"Bearer "+tok()}}); }
  catch(e){ toast(t("net_error")); return null; }
  if(r.status===401){ $("loginErr").textContent="401 · "+t("unauth"); return null; }
  if(!r.ok){ toast("error "+r.status); return null; }
  return r.json();
}
async function load(){
  if(!tok()){ $("login").style.display="block"; $("app").style.display="none"; return; }
  const d = await api("/api/hub/overview");
  if(!d){ $("login").style.display="block"; $("app").style.display="none"; return; }
  DATA = d; $("login").style.display="none"; $("app").style.display="block"; render(); go(state.view);
}
document.addEventListener("DOMContentLoaded", ()=>{
  applyLang(); applyMode();
  const langSel = $("lang"); langSel.value = localStorage.getItem("hub_lang")||"es";
  langSel.addEventListener("change", ()=>{ localStorage.setItem("hub_lang", langSel.value); applyLang(); render(); renderSide(); });
  $("modeBtn").addEventListener("click", ()=>{ state.mode = state.mode==="operator"?"essencial":"operator"; localStorage.setItem("hub_mode", state.mode); applyMode(); render(); });
  $("themeBtn").addEventListener("click", ()=>{ const n = document.documentElement.dataset.theme==="dark"?"light":"dark"; document.documentElement.dataset.theme=n; localStorage.setItem("hub_theme", n); });
  const th = localStorage.getItem("hub_theme"); if(th) document.documentElement.dataset.theme = th;
  $("kbtn").addEventListener("click", openPalette);
  $("palette").addEventListener("click", (e)=>{ if(e.target.id==="palette") closePalette(); });
  $("pinput").addEventListener("input", (e)=>filterPalette(e.target.value));
  $("loginBtn").addEventListener("click", ()=>{ sessionStorage.setItem("hub_token", $("token").value.trim()); load(); });
  $("logoutBtn").addEventListener("click", ()=>{ sessionStorage.removeItem("hub_token"); DATA=null; $("app").style.display="none"; $("login").style.display="block"; $("token").value=""; toast(t("logout_ok")); });
  document.addEventListener("keydown", (e)=>{
    if((e.ctrlKey||e.metaKey) && e.key.toLowerCase()==="k"){ e.preventDefault(); openPalette(); }
    else if(e.key==="Escape"){ closePalette(); }
  });
  renderSide(); load();
});
</script></body></html>
"""
