const { chromium } = require('playwright');
const fs = require('fs');
const N = Object.fromEntries(JSON.parse(fs.readFileSync('narration.json')).map(n => [n.id, n.dur]));
(async () => {
  const B = 'http://127.0.0.1:8000';
  const b = await chromium.launch();
  // 1) connexion hors caméra, pour démarrer la vidéo directement sur l'Accueil
  const pre = await b.newContext({ viewport: { width: 1280, height: 720 } });
  const pp = await pre.newPage();
  await pp.goto(B + '/crm/auth', { waitUntil: 'networkidle' });
  await pp.fill('#login-email', 'demo@example.com'); await pp.fill('#login-password', 'MotDePasse!2026'); await pp.click('#btn-login-submit');
  await pp.waitForURL(u => !u.pathname.includes('/auth'), { timeout: 20000 }); await pp.waitForTimeout(3000);
  if (await pp.isVisible('text="Masquer"')) await pp.click('text="Masquer"');
  // échauffement de l'assistant (le premier appel est plus lent)
  await pp.evaluate(async () => { try { await fetch('/api/ai/health', { credentials: 'include' }); } catch (e) {} });
  // laisse le temps aux loyers de la commune d'arriver (récupérés en arrière-plan)
  await pp.evaluate(async () => { try { await fetch('/api/leads', { credentials: 'include', headers: { Authorization: 'Bearer ' + (localStorage.getItem('veliora_token') || '') } }); } catch (e) {} });
  await pp.waitForTimeout(25000);
  const state = await pre.storageState(); await pre.close();

  const ctx = await b.newContext({ viewport: { width: 1280, height: 720 }, storageState: state, recordVideo: { dir: 'raw', size: { width: 1280, height: 720 } } });
  await ctx.addInitScript(() => {
    window.addEventListener('DOMContentLoaded', () => {
      const c = document.createElement('div'); c.id = 'demo-cursor';
      c.style.cssText = 'position:fixed;z-index:2147483647;left:640px;top:360px;width:22px;height:22px;margin:-4px 0 0 -4px;pointer-events:none;transition:transform .12s;background:no-repeat center/contain url("data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 24 24%22><path d=%22M4 2l14 9-6 1.5 3.5 7-2.6 1.3-3.5-7L5 18z%22 fill=%22%2315202b%22 stroke=%22white%22 stroke-width=%221.4%22 stroke-linejoin=%22round%22/></svg>")';
      document.body.appendChild(c);
      document.addEventListener('mousemove', e => { c.style.left = e.clientX + 'px'; c.style.top = e.clientY + 'px'; }, true);
      document.addEventListener('mousedown', () => { c.style.transform = 'scale(.8)'; }, true);
      document.addEventListener('mouseup', () => { c.style.transform = ''; }, true);
      const w = document.createElement('div');
      w.textContent = 'Démonstration · données fictives';
      w.style.cssText = 'position:fixed;z-index:2147483646;left:14px;bottom:12px;font:600 12px system-ui,sans-serif;color:#15202b;background:rgba(255,255,255,.82);padding:5px 10px;border-radius:999px;pointer-events:none';
      document.body.appendChild(w);
      const st = document.createElement('style');
      st.textContent = '#crm-onboarding,.onboarding-bar,#crawl-dock{display:none!important} html{scroll-behavior:smooth}';
      document.head.appendChild(st);
    });
  });
  const p = await ctx.newPage(); const T0 = Date.now();
  const marks = {}; const mark = id => { marks[id] = (Date.now() - T0) / 1000; };
  const say = async (id, extra = 0.9) => p.waitForTimeout(Math.round((N[id] + extra) * 1000));
  const to = async (sel, opts = {}) => { const box = await p.locator(sel).first().boundingBox(); if (!box) throw new Error('introuvable ' + sel); await p.mouse.move(box.x + box.width * (opts.fx ?? 0.5), box.y + box.height * (opts.fy ?? 0.5), { steps: 28 }); await p.waitForTimeout(250); };
  const click = async (sel, opts) => { await to(sel, opts); await p.mouse.down(); await p.waitForTimeout(90); await p.mouse.up(); };
  const veilleOn = () => p.evaluate(() => { const v = document.getElementById('dx-veille'); if (!v) return; v.dataset.state = 'on'; const t = document.getElementById('dx-veille-title'); if (t) t.textContent = 'Veille active sur Chaville'; const s = v.querySelector('#dx-veille-text, .dx-veille-text, p'); if (s) s.textContent = 'Dernier passage il y a 12 min · prochaine recherche automatique dans 18 min.'; const btn = v.querySelector('button, a'); if (btn) btn.textContent = 'Suivre'; });
  const smooth = async (sel, top, ms) => { await p.evaluate(([sel, top, ms]) => new Promise(res => { const el = sel ? document.querySelector(sel) : (document.scrollingElement); const from = el.scrollTop, t0 = performance.now(); const step = t => { const k = Math.min(1, (t - t0) / ms); const e = k < .5 ? 2 * k * k : 1 - Math.pow(-2 * k + 2, 2) / 2; el.scrollTop = from + (top - from) * e; k < 1 ? requestAnimationFrame(step) : res(); }; requestAnimationFrame(step); }), [sel, top, ms]); };

  await p.goto(B + '/crm', { waitUntil: 'networkidle' }); await p.waitForTimeout(2500);
  await veilleOn(); await p.waitForTimeout(700);

  // ── Scène 1 : Accueil ──
  mark('accueil');
  await p.waitForTimeout(1500); await to('#radar-greeting'); await p.waitForTimeout(2200); await to('#dx-summary', { fx: 0.3 });
  await p.waitForTimeout(2600); await to('.dx-kpis', { fx: 0.2 }); await p.waitForTimeout(1600); await to('.dx-kpis', { fx: 0.55 });
  await p.waitForTimeout(Math.max(0, (N.accueil + 0.9) * 1000 - 10500));

  // ── Scène 2 : liste d'appels ──
  mark('liste');
  const scroller = await p.evaluate(() => { let el = document.querySelector('#radar-priorities'); while (el && el !== document.body) { const s = getComputedStyle(el); if (/(auto|scroll)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 20) { el.dataset.demoScroll = '1'; return true; } el = el.parentElement; } return false; });
  const SC = scroller ? '[data-demo-scroll]' : null;
  await smooth(SC, 520, 1800); await p.waitForTimeout(500);
  await to('#radar-priorities .dx-row >> nth=0', { fx: 0.25 }); await p.waitForTimeout(2200);
  await to('#radar-priorities .dx-row >> nth=1', { fx: 0.3 }); await p.waitForTimeout(1800);
  await to('#radar-priorities .dx-row >> nth=2', { fx: 0.3 });
  await p.waitForTimeout(Math.max(0, (N.liste + 0.9) * 1000 - 8200));

  // ── Scène 3 : la fiche ──
  mark('fiche');
  await click('#radar-priorities .dx-row >> nth=0', { fx: 0.3 }); await p.waitForTimeout(1900);
  await to('#drawer-key-facts', { fx: 0.5, fy: 0.3 }).catch(() => {});
  await smooth('#drawer-body', 200, 2600); await p.waitForTimeout(1800);
  await smooth('#drawer-body', 430, 2400);
  await p.waitForTimeout(Math.max(0, (N.fiche + 0.9) * 1000 - 9600));

  // ── Scène 4 : appel + prise en charge ──
  mark('charge');
  const jy = await p.evaluate(() => { const b = document.getElementById('drawer-journey-affaire'); const body = document.getElementById('drawer-body'); return b ? b.getBoundingClientRect().top - body.getBoundingClientRect().top + body.scrollTop - 200 : 900; });
  await smooth('#drawer-body', jy, 1800); await p.waitForTimeout(500);
  await to('#drawer-journey-call'); await p.waitForTimeout(1300);
  await click('#drawer-journey-affaire'); await p.waitForTimeout(1500);
  await p.waitForTimeout(600);

  // ── Scène 5 : pipeline (la prise en charge y amène directement) ──
  mark('pipeline');
  await p.waitForTimeout(1500);
  await to('#view-pipeline .pipeline-card, #view-pipeline [class*="card"]', { fx: 0.5, fy: 0.5 }).catch(() => to('#view-pipeline', { fx: 0.2, fy: 0.5 }));
  await p.waitForTimeout(Math.max(0, (N.pipeline + 0.9) * 1000 - 2800));

  // ── Scène 6 : assistant ──
  mark('assistant');
  await to('text="Outils"'); await p.waitForTimeout(300);
  await p.evaluate(() => document.querySelector('.nav-item[data-view="ai"]').click());
  await p.waitForTimeout(1300);
  await click('#ai-input'); await p.keyboard.type('Qui dois-je appeler en premier ce matin ?', { delay: 38 });
  await p.waitForTimeout(300); await click('#ai-send');
  await p.waitForFunction(() => /Prospect|Priorit|#\d/.test(document.querySelector('#view-ai')?.innerText || ''), null, { timeout: 45000 }).catch(() => {});
  // attendre la fin de l'écriture : texte stable pendant 1,5 s
  let last = -1, stable = 0;
  for (let i = 0; i < 60 && stable < 3; i++) { const n = await p.evaluate(() => (document.querySelector('#view-ai')?.innerText || '').length); stable = n === last ? stable + 1 : 0; last = n; await p.waitForTimeout(500); }
  await p.waitForTimeout(2600);
  const since = (Date.now() - T0) / 1000 - marks.assistant;
  await p.waitForTimeout(Math.max(0, (N.assistant + 0.9 - since) * 1000));

  // ── Scène 7 : prospects ──
  mark('prospects');
  await click('.nav-item[data-view="leads"]:visible'); await p.waitForTimeout(1600);
  const sc2 = await p.evaluate(() => { let el = document.querySelector('#view-leads table, #view-leads .leads-table, #view-leads tbody'); while (el && el !== document.body) { const s = getComputedStyle(el); if (/(auto|scroll)/.test(s.overflowY) && el.scrollHeight > el.clientHeight + 20) { el.dataset.demoScroll2 = '1'; return true; } el = el.parentElement; } return false; });
  await smooth(sc2 ? '[data-demo-scroll2]' : null, 330, 2200); await p.waitForTimeout(1200);
  await smooth(sc2 ? '[data-demo-scroll2]' : null, 640, 2200);
  await p.waitForTimeout(Math.max(0, (N.prospects + 0.9) * 1000 - 7400));

  // ── Scène 8 : carton de fin ──
  mark('fin');
  await p.evaluate(() => { const d = document.createElement('div'); d.style.cssText = 'position:fixed;inset:0;z-index:2147483645;background:#15202b;color:#fff;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;opacity:0;transition:opacity .7s;font-family:Fraunces,Georgia,serif'; d.innerHTML = '<div style="font-size:64px;letter-spacing:-.01em">Veliora</div><div style="font:500 24px Manrope,system-ui,sans-serif;color:#e3c08a;max-width:760px;text-align:center;line-height:1.4">Moins de temps à trier les portails,<br>plus de temps avec les bons vendeurs.</div><div style="font:600 15px Manrope,system-ui,sans-serif;color:#b9c4cd;margin-top:14px">500 € HT / mois / agence · collaborateurs illimités</div>'; document.body.appendChild(d); document.getElementById('demo-cursor').style.display = 'none'; requestAnimationFrame(() => d.style.opacity = 1); });
  await say('fin', 1.6);
  mark('end');
  await ctx.close(); await b.close();
  const f = fs.readdirSync('raw').filter(x => x.endsWith('.webm')).map(x => ({ x, t: fs.statSync('raw/' + x).mtimeMs })).sort((a, b) => b.t - a.t)[0].x;
  fs.writeFileSync('marks.json', JSON.stringify({ file: 'raw/' + f, marks }, null, 1));
  console.log(JSON.stringify(marks));
})().catch(e => { console.error('ERREUR', e.message.split('\n')[0]); process.exit(1); });
