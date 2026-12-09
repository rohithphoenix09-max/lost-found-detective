const $ = (selector, root = document) => root.querySelector(selector);
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const routes = ['home','login','register','dashboard','report-lost','report-found','matches','verification','notifications','admin'];
let user = null;
let route = 'home';
let reportSubmissionKey = null;
let toastTimer;

function currentRoute() {
  const name = location.hash.replace(/^#\/?/, '').split('/')[0];
  return routes.includes(name) ? name : 'home';
}
function go(name) {
  location.hash = `/${routes.includes(name) ? name : 'home'}`;
}
function submissionKey() {
  return globalThis.crypto?.randomUUID?.() || 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const n = Math.random() * 16 | 0;
    return (c === 'x' ? n : (n & 3 | 8)).toString(16);
  });
}
async function api(url, options = {}) {
  const headers = new Headers(options.headers || {});
  if (url === '/api/reports') {
    reportSubmissionKey ||= submissionKey();
    headers.set('X-Submission-Key', reportSubmissionKey);
  }
  let response;
  try {
    response = await fetch(url, {...options, headers, credentials:'same-origin'});
  } catch {
    throw new Error('The server could not be reached. Check your connection and try again.');
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && user && !['login','register'].includes(currentRoute())) {
      user = null;
      go('login');
    }
    throw new Error(data.detail || 'The request could not be completed.');
  }
  if (url === '/api/reports') reportSubmissionKey = null;
  return data;
}
function icon(name) {
  const paths = {
    home:'<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z"/>',
    lost:'<path d="M12 3v12m0 0 4-4m-4 4-4-4M4 19h16"/>',
    found:'<path d="M12 3v12m0 0 4-4m-4 4-4-4M4 19h16"/>',
    matches:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5M8 10h5m-2.5-2.5v5"/>',
    verify:'<path d="m5 12 4 4L19 6"/><path d="M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20Z"/>',
    bell:'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9m-8 12a2 2 0 0 0 4 0"/>',
    admin:'<path d="M4 4h7v7H4zM13 4h7v4h-7zM13 10h7v10h-7zM4 13h7v7H4z"/>',
    shield:'<path d="M12 22s8-4 8-11V5l-8-3-8 3v6c0 7 8 11 8 11Z"/><path d="m9 12 2 2 4-4"/>',
    search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
    spark:'<path d="m12 3 1.9 5.8L20 11l-6.1 2.2L12 19l-1.9-5.8L4 11l6.1-2.2L12 3Z"/><path d="m19 14 1.2 2.8L23 18l-2.8 1.2L19 22l-1.2-2.8L15 18l2.8-1.2L19 14Z"/>',
    menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
    arrow:'<path d="M5 12h14m-6-6 6 6-6 6"/>',
    photo:'<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
    clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    pin:'<path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/>',
    check:'<path d="m5 12 4 4L19 6"/>',
    logout:'<path d="M10 17l5-5-5-5m5 5H3m10-9h5a3 3 0 0 1 3 3v12a3 3 0 0 1-3 3h-5"/>',
    package:'<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="M3 8v9l9 5 9-5V8M12 13v9"/>'
  };
  return `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${paths[name] || paths.spark}</svg>`;
}
function navLink(name, label) {
  return `<a class="nav-link ${route === name ? 'active' : ''}" href="#/${name}" ${route === name ? 'aria-current="page"' : ''}>${icon(name === 'dashboard' ? 'home' : name === 'report-lost' ? 'lost' : name === 'report-found' ? 'found' : name === 'matches' ? 'matches' : name === 'verification' ? 'verify' : name === 'notifications' ? 'bell' : 'admin')}<span>${label}</span></a>`;
}
function shell(content) {
  const initial = esc((user?.name || 'U').trim().slice(0,1).toUpperCase());
  return `<div class="app-shell">
    <aside class="sidebar" id="sidebar" aria-label="Main navigation">
      <a class="brand" href="#/dashboard"><span class="brand-mark">${icon('spark')}</span><span>Lost &amp; Found<small>DETECTIVE</small></span></a>
      <div class="nav-label">WORKSPACE</div>${navLink('dashboard','Overview')}${navLink('report-lost','Report lost')}${navLink('report-found','Report found')}${navLink('matches','AI matches')}${navLink('verification','Verification')}${navLink('notifications','Notifications')}
      ${user?.role === 'admin' ? `<div class="nav-label">OPERATIONS</div>${navLink('admin','Admin center')}` : ''}
      <div class="side-bottom"><div class="user-mini"><span class="avatar">${initial}</span><span class="user-mini-copy"><b>${esc(user?.name)}</b><small>${esc(user?.email)}</small></span></div><button class="icon-button" data-action="logout" aria-label="Sign out">${icon('logout')}</button></div>
    </aside>
    <div class="main-column"><header class="topbar"><button class="mobile-menu" data-action="menu" aria-label="Toggle navigation" aria-expanded="false">${icon('menu')}</button><div class="crumb">${esc(route.replaceAll('-',' '))}</div><div class="top-user"><span>${esc(user?.name)}</span><span class="avatar small-avatar">${initial}</span></div></header>
      <main id="page" class="page">${content}</main><footer class="app-footer">${icon('shield')} AI signals support review; people decide ownership and recovery.</footer>
    </div>
  </div>`;
}
function heading(title, eyebrow, subtitle, action = '') {
  return `<div class="page-heading"><div><div class="eyebrow">${eyebrow}</div><h1>${title}</h1><p>${subtitle}</p></div>${action}</div>`;
}
function homePage() {
  return `<div class="public"><header class="public-nav"><a class="brand" href="#/home"><span class="brand-mark">${icon('spark')}</span><span>Lost &amp; Found<small>DETECTIVE</small></span></a><div><a href="#/login" class="plain-link">Sign in</a><a href="#/register" class="button">Create account ${icon('arrow')}</a></div></header>
    <section class="home-hero"><div class="home-copy"><div class="eyebrow"><span class="live-dot"></span> A smarter way to bring things home</div><h1>Lost something?<br><span>Follow the clues.</span></h1><p>Share a lost or found item. Real image and language models compare reports with timing and area context, then give people a private lead to review.</p><div class="home-actions"><a href="#/register" class="button large">Start a report ${icon('arrow')}</a><a href="#/login" class="plain-link">I already have an account</a></div><div class="home-trust">${icon('shield')} Private reports <i></i> ${icon('spark')} AI-assisted leads <i></i> ${icon('verify')} Human-verified recovery</div></div>
    <div class="hero-art" aria-label="Illustration of the item comparison process"><div class="art-orbit orbit-one"></div><div class="art-orbit orbit-two"></div><div class="art-card"><div class="art-top"><span>CASE FILE · 024</span><span class="pill">ANALYSIS</span></div><div class="art-compare"><div>${icon('photo')}<b>Photo</b><small>CLIP vision</small></div><span>+</span><div>${icon('matches')}<b>Description</b><small>Meaning match</small></div></div><div class="art-lines"><i></i><i></i><i></i></div><div class="art-score"><span>Signals combined</span><b>People decide</b></div></div><span class="spark spark-one">${icon('spark')}</span><span class="spark spark-two">${icon('check')}</span></div></section>
    <section class="feature-row"><article><b class="feature-icon">${icon('package')}</b><h3>Share useful clues</h3><p>Report what was lost or found, add a photo, and keep the most identifying detail private.</p></article><article><b class="feature-icon">${icon('matches')}</b><h3>Review evidence clearly</h3><p>See separate image, description, date, and area scores with a plain-language explanation.</p></article><article><b class="feature-icon">${icon('shield')}</b><h3>Recover with care</h3><p>Verify ownership privately, agree on a public handoff, and request staff approval.</p></article></section>
    <div class="home-footnote">Similarity can suggest a lead. It cannot prove ownership or replace a human review.</div></div>`;
}
function authPage(mode) {
  const login = mode === 'login';
  return `<div class="public-auth"><div class="auth-wrap"><div class="auth-aside"><a class="brand" href="#/home"><span class="brand-mark">${icon('spark')}</span><span>Lost &amp; Found<small>DETECTIVE</small></span></a><div class="eyebrow">${login ? 'WELCOME BACK' : 'JOIN YOUR COMMUNITY'}</div><h1>${login ? 'Pick up where\nyou left off.' : 'Give lost items\na way home.'}</h1><p>Manage your reports, private match suggestions, and safe recovery updates in one place.</p><div class="auth-bubble">${icon('shield')} Your reports and photos are visible only to you and people involved in a potential match.</div></div>
    <section class="panel auth-card"><div class="eyebrow">ACCOUNT</div><h2>${login ? 'Sign in' : 'Create your account'}</h2><form data-form="auth"><input type="hidden" name="mode" value="${mode}">${login ? '' : `<label>Full name<input name="name" required minlength="2" maxlength="80" autocomplete="name" placeholder="Your name"></label>`}<label>Email address<input name="email" type="email" required maxlength="254" autocomplete="email" placeholder="you@example.com"></label><label>Password<input name="password" type="password" required minlength="10" maxlength="128" autocomplete="${login ? 'current-password' : 'new-password'}" placeholder="At least 10 characters"></label><button class="button full" type="submit">${login ? 'Sign in' : 'Create account'} ${icon('arrow')}</button><div class="form-msg" role="status" aria-live="polite"></div></form><p class="auth-switch">${login ? `New here? <a href="#/register">Create an account</a>` : `Already registered? <a href="#/login">Sign in</a>`}</p></section></div></div>`;
}
const categories = ['other','electronics','clothing','bags','wallets','keys','documents','jewelry','accessories'];
function reportPage(type) {
  const dateLabel = type === 'lost' ? 'Date last seen' : 'Date found';
  return `${heading(`Report ${type} item`,'NEW REPORT','Keep public information general. Your longer description and ownership answer stay private.')}
    <section class="panel form-panel"><div class="form-intro"><span class="form-intro-icon">${icon('package')}</span><div><b>${type === 'lost' ? 'Start a lost-item case' : 'Help an item find its owner'}</b><small>AI compares the report with open reports of the opposite type.</small></div></div>
    <form data-form="report"><input type="hidden" name="report_type" value="${type}"><div class="form-grid">
      <label>Item title<input name="title" maxlength="100" required placeholder="Blue wallet"></label>
      <label>Category<select name="category" required>${categories.map(c => `<option value="${c}">${c[0].toUpperCase()+c.slice(1)}</option>`).join('')}</select></label>
      <label>${dateLabel}<input type="date" name="item_date" required max="${new Date().toISOString().slice(0,10)}"></label>
      <label>General area <span class="hint">(no home address or GPS)</span><input name="location" maxlength="120" required placeholder="North campus library"></label>
      <label class="wide">Private item description<textarea name="description" rows="4" maxlength="2000" required placeholder="Describe color, shape, brand, and other clues. The matching models compare this privately."></textarea></label>
      <label class="wide">Private ownership question<input name="secret_question" maxlength="180" required placeholder="What distinctive detail would prove this is yours?"></label>
      <label class="wide">Your private answer<input name="secret_answer" minlength="2" maxlength="200" required placeholder="Only you should know this detail"></label>
      <label class="wide upload-box">Item photo <span class="hint">JPG, PNG, or WEBP · up to 5 MB</span><input name="image" type="file" accept="image/png,image/jpeg,image/webp" required><small class="file-name">Choose a clear photo</small></label>
    </div><div class="form-actions"><button class="button" type="submit">Save private report ${icon('arrow')}</button><a href="#/dashboard" class="plain-link">Cancel</a></div><div class="form-msg" role="status" aria-live="polite"></div></form></section>`;
}
function percent(value) { return Math.round(Math.max(0, Math.min(1, Number(value) || 0)) * 100); }
function signalLabel(name) { return ({image:'Image similarity',description:'Description similarity',time:'Time relevance',location:'Location relevance'})[name] || name; }
function explanation(m) {
  const d = m.details || {};
  const reasons = [];
  reasons.push(`${percent(m.signals.image)}% image similarity measured by CLIP.`);
  reasons.push(`${percent(m.signals.description)}% semantic description similarity measured by Sentence Transformers.`);
  reasons.push(`Reports are ${Number(d.days_apart) || 0} day(s) apart; time relevance is ${percent(m.signals.time)}%.`);
  const terms = Array.isArray(d.shared_location_terms) ? d.shared_location_terms : [];
  reasons.push(terms.length ? `The coarse area labels share “${terms.map(esc).join('”, “')}”; location relevance is ${percent(m.signals.location)}%.` : `Area-label overlap is ${percent(m.signals.location)}%; location is only a coarse clue.`);
  return `<div class="explanation"><div class="eyebrow">WHY THIS LEAD APPEARED</div><ul>${reasons.map(reason => `<li>${reason}</li>`).join('')}</ul><small>Signals rank reports for human review; they do not establish item identity or ownership.</small></div>`;
}
function matchCard(m) {
  const image = (label, part) => `<div class="match-item"><img loading="lazy" decoding="async" src="${esc(part.image_url)}" alt="Private ${label.toLowerCase()} item photo"><div class="eyebrow">${label}</div><b>${esc(part.title)}</b><small>${esc(part.date)} · ${esc(part.area)}</small></div>`;
  let actions = '';
  if (m.status === 'suggested' && m.is_lost_owner) actions = `<div class="verify-box"><b>Private ownership question</b><p>${esc(m.verification_question)}</p><form data-form="verify" data-id="${m.id}"><label>Answer privately<input name="answer" required minlength="2" maxlength="500" autocomplete="off" placeholder="Your private answer"></label><button class="button small" type="submit">Check answer</button></form><small>${m.verification_attempts}/5 attempts used</small></div>`;
  if (m.status === 'verification_pending_review' && !m.is_lost_owner) actions = `<div class="verify-box"><b>The claimant answered correctly.</b><p>Review the claim yourself. The AI does not approve ownership.</p><button class="button small" data-action="claim-accept" data-id="${m.id}">Accept claim</button> <button class="button small secondary" data-action="claim-decline" data-id="${m.id}">Dismiss</button></div>`;
  if (m.status === 'claim_accepted') actions = `<div class="verify-box"><b>Claim accepted by the item holder</b><form data-form="recovery" data-id="${m.id}"><label>Public meeting place<input name="public_meeting_place" required maxlength="160" placeholder="Campus security desk"></label><label>Proposed handoff time<input name="proposed_time" type="datetime-local" required></label><button class="button small" type="submit">Propose recovery</button></form></div>`;
  let recovery = '';
  if (m.recovery) {
    const r = m.recovery;
    recovery = `<div class="recovery-box"><b>Recovery plan <span class="status">${esc(r.status.replaceAll('_',' '))}</span></b><p>${esc(r.public_meeting_place)} · ${esc(r.proposed_time)}</p>
      ${r.status === 'proposed' ? `<button class="button small" data-action="recovery-accept" data-id="${m.id}">Accept plan</button> <button class="button small secondary" data-action="recovery-decline" data-id="${m.id}">Decline</button>` : ''}
      ${r.status === 'pending_staff' ? `<p class="muted-note">Both participants agreed. Waiting for authorized staff approval.</p>` : ''}
      ${r.status === 'agreed' ? `<p>Staff approved the plan. Meet in public and confirm after the handoff.</p><button class="button small" data-action="complete" data-id="${m.id}">Confirm item handoff</button>` : ''}
      ${r.status === 'completed' ? '<p>Both participants confirmed recovery.</p>' : ''}
      ${r.staff_reviewed_at ? `<small>Staff ${r.staff_decision === 'accept' ? 'approved' : 'declined'} · ${esc(r.staff_reviewed_at)}</small>` : ''}</div>`;
  }
  const signalRows = Object.entries(m.signals || {}).map(([key,value]) => `<div><span>${esc(signalLabel(key))}</span><b>${percent(value)}%</b><i><em style="width:${percent(value)}%"></em></i></div>`).join('');
  const modelInfo = Object.entries(m.models || {}).map(([key,value]) => `${esc(signalLabel(key))}: ${esc(value)}`).join(' · ');
  return `<article class="match-card"><div class="match-heading"><div><div class="eyebrow">AI POTENTIAL MATCH · CASE ${m.id}</div><strong class="score">${percent(m.score)}<small>%</small></strong><div class="score-caption">combined similarity score</div></div><span class="status">${esc(m.status.replaceAll('_',' '))}</span></div>
    <div class="match-items">${image('LOST',m.lost)}${image('FOUND',m.found)}</div><div class="score-grid">${signalRows}</div>${explanation(m)}
    <details class="model-info"><summary>Models and scoring method</summary><p>${modelInfo}</p><small>Weights: image 40%, description 35%, time 15%, location 10%.</small></details>${actions}${recovery}</article>`;
}
function emptyState(title, body, action = '') { return `<div class="empty-state"><span class="empty-icon">${icon('search')}</span><b>${title}</b><p>${body}</p>${action}</div>`; }
function progressChart(rows) {
  const max = Math.max(1, ...rows.flatMap(r => [r.lost, r.found, r.recovered]));
  return `<div class="activity-chart" role="img" aria-label="Monthly lost, found, and recovered report counts">${rows.map(row => `<div class="chart-month"><div class="chart-bars"><i title="${row.lost} lost" class="lost-bar" style="height:${row.lost ? Math.max(5,row.lost/max*100) : 0}%"></i><i title="${row.found} found" class="found-bar" style="height:${row.found ? Math.max(5,row.found/max*100) : 0}%"></i><i title="${row.recovered} recovered" class="recovered-bar" style="height:${row.recovered ? Math.max(5,row.recovered/max*100) : 0}%"></i></div><small>${esc(row.month.slice(5))}</small></div>`).join('')}</div><div class="chart-legend"><span><i class="lost-bar"></i>Lost</span><span><i class="found-bar"></i>Found</span><span><i class="recovered-bar"></i>Recovered</span></div>`;
}
function agentPanel(agents = {}) {
  const names = {image:'Image Analysis Agent',description:'Description Analysis Agent',time:'Time Analysis Agent',location:'Location Analysis Agent',matching:'Matching Agent',verification:'Verification Agent',notification:'Notification Agent'};
  return `<div class="agent-list">${Object.entries(names).map(([key,name]) => `<div class="agent-row"><span class="agent-orb">${icon(key === 'image' ? 'photo' : key === 'description' || key === 'matching' ? 'spark' : key === 'time' ? 'clock' : key === 'location' ? 'pin' : key === 'verification' ? 'verify' : 'bell')}</span><span class="agent-copy"><b>${name}</b><small>${esc(agents[key] || 'status unavailable')}</small></span><span class="agent-state ${String(agents[key] || '').includes('missing') ? 'not-ready' : ''}">${String(agents[key] || '').includes('missing') ? 'Check setup' : 'Available'}</span></div>`).join('')}</div>`;
}
async function dashboardPage() {
  const [analytics,reports,matches,notices,health] = await Promise.all([api('/api/analytics'),api('/api/reports/mine'),api('/api/matches'),api('/api/notifications'),api('/api/health')]);
  const c = analytics.counts;
  return `${heading(`Welcome, ${esc(user.name)}`,'YOUR WORKSPACE','A clear view of your reports, potential matches, and next steps.',`<a class="button" href="#/report-lost">New report ${icon('arrow')}</a>`)}
    <section class="stat-grid"><article class="stat-card"><span class="stat-icon blue">${icon('lost')}</span><small>Lost reports</small><b>${c.lost_reports}</b></article><article class="stat-card"><span class="stat-icon purple">${icon('matches')}</span><small>Potential matches</small><b>${c.potential_matches}</b></article><article class="stat-card"><span class="stat-icon amber">${icon('bell')}</span><small>Unread updates</small><b>${notices.filter(n => !n.is_read).length}</b></article><article class="stat-card"><span class="stat-icon teal">${icon('found')}</span><small>Found reports</small><b>${c.found_reports}</b></article><article class="stat-card"><span class="stat-icon green">${icon('check')}</span><small>Items recovered</small><b>${c.recovered_items}</b></article><article class="stat-card"><span class="stat-icon rose">${icon('verify')}</span><small>Pending verification</small><b>${c.pending_verifications}</b></article></section>
    <div class="quick-grid"><a href="#/report-lost" class="quick-card"><span>${icon('lost')}</span><b>Report a lost item</b><small>Add the clues you remember</small></a><a href="#/report-found" class="quick-card"><span>${icon('found')}</span><b>Report a found item</b><small>Help its owner find it</small></a><a href="#/matches" class="quick-card"><span>${icon('matches')}</span><b>Review AI leads</b><small>Compare measured signals</small></a></div>
    <div class="split-dashboard"><section class="panel"><div class="panel-head"><div><div class="eyebrow">RECENT ACTIVITY</div><h2>Your reports</h2></div><a href="#/report-lost">+ New report</a></div><label class="search-box">${icon('search')}<input id="report-search" type="search" placeholder="Search your reports" aria-label="Search your reports"><span class="search-count">${reports.length} reports</span></label><div id="report-results">${reportRows(reports)}</div></section>
      <section class="panel analytics-panel"><div class="eyebrow">YOUR ACTIVITY</div><h2>Reports over time</h2><p class="muted-note">Monthly counts from your saved reports.</p>${progressChart(analytics.monthly_activity)}<div class="agent-subhead"><div class="eyebrow">MODEL AVAILABILITY</div><h2>AI agents</h2><p class="muted-note">These are setup states; execution history is shown to administrators.</p></div>${agentPanel(health.agents)}</section></div>
    <section class="panel category-panel"><div class="eyebrow">REPORT MIX</div><h2>Most reported categories</h2>${analytics.categories.length ? `<div class="category-bars">${analytics.categories.map(item => `<div><span>${esc(item.category)}</span><i><em style="width:${Math.max(4,item.count/Math.max(...analytics.categories.map(x=>x.count))*100)}%"></em></i><b>${item.count}</b></div>`).join('')}</div>` : '<p class="empty-small">Categories will appear after reports are submitted.</p>'}</section>`;
}
function reportRows(reports) {
  return reports.length ? `<div class="table-wrap"><table><thead><tr><th>ITEM</th><th>CATEGORY</th><th>TYPE</th><th>DATE</th><th>STATUS</th></tr></thead><tbody>${reports.slice(0,8).map(r => `<tr><td>${esc(r.title)}</td><td>${esc(r.category)}</td><td>${esc(r.report_type)}</td><td>${esc(r.item_date)}</td><td><span class="status">${esc(r.status)}</span></td></tr>`).join('')}</tbody></table></div>` : '<p class="empty-small">No reports match. Add a report to start a case.</p>';
}
async function matchesPage(verificationOnly = false) {
  const matches = await api('/api/matches');
  const filtered = verificationOnly ? matches.filter(m => ['suggested','verification_pending_review','claim_accepted','recovery_pending_staff','recovery_agreed'].includes(m.status)) : matches;
  const title = verificationOnly ? 'Ownership verification' : 'AI match dashboard';
  const sub = verificationOnly ? 'Participants review private ownership clues and decide what happens next.' : 'Compare actual model signals, understand the match explanation, and continue securely.';
  return `${heading(title,verificationOnly ? 'PRIVATE OWNERSHIP REVIEW' : 'AI-POWERED COMPARISON',sub)}<div class="match-disclaimer">${icon('shield')} Similarity ranks potential leads; it does not confirm that two reports describe the same item. Only participants and authorized staff move the case forward.</div><div class="match-list">${filtered.length ? filtered.map(matchCard).join('') : emptyState(verificationOnly ? 'No verification steps are waiting' : 'No potential matches yet','When a complementary report is submitted, the actual image, text, time, and area agents will compare it with your reports.',`<a class="button small" href="#/report-lost">Create a report</a>`)}</div>`;
}
async function notificationsPage() {
  const items = await api('/api/notifications');
  return `${heading('Notifications','PRIVATE UPDATES','Match, verification, and recovery updates for your account.')}
    <section class="panel notification-page">${items.length ? items.map(n => `<article class="notice-row ${n.is_read ? 'read' : ''}"><span class="notice-icon">${icon('bell')}</span><div><b>${esc(n.message)}</b><small>${esc(n.created_at)}</small></div><div class="notice-actions"><a href="#/matches">Review case</a>${n.is_read ? '<small>Read</small>' : `<button class="button tiny secondary" data-action="read-notice" data-id="${n.id}">Mark read</button>`}</div></article>`).join('') : emptyState('You’re all caught up','Updates appear here when a potential match or recovery step needs attention.')}</section>`;
}
function runRows(runs) {
  return runs.length ? `<div class="table-wrap"><table><thead><tr><th>AGENT</th><th>TASK</th><th>RESULT</th><th>TIME</th><th>STATUS</th></tr></thead><tbody>${runs.slice(0,40).map(r => `<tr><td>${esc(r.agent_name)}</td><td class="wrap-cell">${esc(r.task)}</td><td class="wrap-cell">${esc(r.result_summary)}${r.error_type ? `<small class="error-detail">${esc(r.error_type)}</small>` : ''}</td><td>${Number(r.duration_ms).toFixed(1)} ms</td><td><span class="status ${r.status === 'error' ? 'status-error' : ''}">${esc(r.status)}</span></td></tr>`).join('')}</tbody></table></div>` : '<p class="empty-small">No agent executions have been recorded yet. Submit reports to create real execution logs.</p>';
}
async function adminPage() {
  if (user?.role !== 'admin') throw new Error('Admin access required.');
  const [overview,logs,audit] = await Promise.all([api('/api/admin/overview'),api('/api/admin/agent-runs'),api('/api/admin/audit-logs')]);
  const c = overview.counts;
  const stats = [['Users',c.users],['Open reports',c.open_reports],['AI matches',c.matches],['Items recovered',c.recoveries],['Staff approvals',c.pending_staff_approvals]];
  return `${heading('Admin operations','TRUST & OPERATIONS','Monitor real system activity, moderate reports, and review recovery plans.')}
    <section class="stat-grid admin-stats">${stats.map(([label,value]) => `<article class="stat-card"><small>${esc(label)}</small><b>${value}</b></article>`).join('')}</section>
    <div class="split-dashboard admin-grid"><section class="panel"><div class="eyebrow">SEVEN AGENTS</div><h2>System readiness</h2>${agentPanel(overview.agents)}<p class="muted-note">Recent work below comes from persisted backend execution logs, including actual durations and errors.</p></section><section class="panel"><div class="eyebrow">DATABASE ANALYTICS</div><h2>Platform activity</h2>${progressChart(overview.analytics.monthly_activity)}<div class="admin-metric-row">${Object.entries(overview.analytics.counts).map(([k,v]) => `<div><small>${esc(k.replaceAll('_',' '))}</small><b>${esc(v)}${k === 'recovery_success_rate' ? '%' : ''}</b></div>`).join('')}</div></section></div>
    <section class="panel admin-panel"><div class="panel-head"><div><div class="eyebrow">ACTUAL BACKEND EXECUTION</div><h2>Agent intelligence center</h2></div><span class="status">${logs.runs.length} recent events</span></div>${runRows(logs.runs)}</section>
    <section class="panel admin-panel"><div class="eyebrow">STAFF REVIEW</div><h2>Recovery approvals</h2>${overview.pending_recoveries.length ? `<div class="table-wrap"><table><thead><tr><th>CASE</th><th>PUBLIC MEETING</th><th>PROPOSED TIME</th><th>ACTION</th></tr></thead><tbody>${overview.pending_recoveries.map(r => `<tr><td>${esc(r.lost_title)} ↔ ${esc(r.found_title)} · #${r.match_id}</td><td>${esc(r.public_meeting_place)}</td><td>${esc(r.proposed_time)}</td><td><button class="button tiny" data-action="staff-approve" data-id="${r.match_id}">Approve</button> <button class="button tiny secondary" data-action="staff-decline" data-id="${r.match_id}">Decline</button></td></tr>`).join('')}</tbody></table></div>` : '<p class="empty-small">No recovery plans are waiting for staff review.</p>'}</section>
    <section class="panel admin-panel"><div class="eyebrow">REPORT MODERATION</div><h2>Recent reports</h2><div class="table-wrap"><table><thead><tr><th>ITEM</th><th>REPORTER</th><th>TYPE</th><th>STATUS</th><th>ACTION</th></tr></thead><tbody>${overview.reports.map(r => `<tr><td>${esc(r.title)}</td><td>${esc(r.reporter)}</td><td>${esc(r.report_type)}</td><td>${esc(r.status)}</td><td>${r.status === 'open' ? `<button class="button tiny secondary" data-action="admin-close" data-id="${r.id}">Close</button>` : `<button class="button tiny secondary" data-action="admin-open" data-id="${r.id}">Reopen</button>`}</td></tr>`).join('') || '<tr><td colspan="5">No reports.</td></tr>'}</tbody></table></div></section>
    <details class="panel admin-panel audit-panel"><summary><span class="eyebrow">SECURITY EVENTS</span><b>Audit log · ${audit.length} recent actions</b></summary><div class="table-wrap"><table><thead><tr><th>TIME</th><th>ACTOR</th><th>EVENT</th><th>SUBJECT</th><th>SAFE METADATA</th></tr></thead><tbody>${audit.map(a => `<tr><td>${esc(a.created_at)}</td><td>${esc(a.actor_name || 'System')}</td><td>${esc(a.event)}</td><td>${esc(a.subject_type)} ${esc(a.subject_id)}</td><td class="wrap-cell">${esc(JSON.stringify(a.details))}</td></tr>`).join('') || '<tr><td colspan="5">No events.</td></tr>'}</tbody></table></div></details>`;
}
async function render() {
  route = currentRoute();
  const app = $('#app');
  if (!app) return;
  if (['dashboard','report-lost','report-found','matches','verification','notifications','admin'].includes(route) && !user) {
    go('login');
    return;
  }
  if (route === 'home') { app.innerHTML = homePage(); return; }
  if (route === 'login' || route === 'register') { app.innerHTML = authPage(route); return; }
  app.innerHTML = shell(`<div class="page-loading"><span class="spinner"></span><span>Loading your workspace…</span></div>`);
  try {
    let content;
    if (route === 'dashboard') content = await dashboardPage();
    else if (route === 'report-lost') content = reportPage('lost');
    else if (route === 'report-found') content = reportPage('found');
    else if (route === 'matches') content = await matchesPage();
    else if (route === 'verification') content = await matchesPage(true);
    else if (route === 'notifications') content = await notificationsPage();
    else if (route === 'admin') content = await adminPage();
    else content = homePage();
    if (route !== currentRoute()) return;
    $('#page').innerHTML = content;
    bindSearch();
    bindFileName();
  } catch (error) {
    if (route !== currentRoute()) return;
    $('#page').innerHTML = `<div class="error-state"><b>We couldn’t load this page.</b><p>${esc(error.message)}</p><button class="button small" data-action="retry">Try again</button></div>`;
  }
}
function bindSearch() {
  const input = $('#report-search');
  if (!input) return;
  let timer;
  input.addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const output = $('#report-results');
      if (!output) return;
      output.innerHTML = '<div class="inline-loading"><span class="spinner small-spinner"></span> Searching your reports…</div>';
      try {
        const q = encodeURIComponent(input.value.trim());
        const reports = await api(`/api/reports/mine?q=${q}`);
        output.innerHTML = reportRows(reports);
      } catch (error) { output.innerHTML = `<p class="inline-error">${esc(error.message)}</p>`; }
    }, 220);
  });
}
function bindFileName() {
  const input = $('input[type="file"]');
  input?.addEventListener('change', () => {
    const label = $('.file-name');
    if (label) label.textContent = input.files?.[0]?.name || 'Choose a clear photo';
  });
}
function showMessage(message) {
  let toast = $('.toast-message');
  if (!toast) {
    toast = document.createElement('div');
    toast.className = 'toast-message';
    toast.setAttribute('role','alert');
    document.body.append(toast);
  }
  toast.textContent = message;
  toast.classList.add('visible');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => toast.classList.remove('visible'), 4500);
}
function jsonOptions(body) { return {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}; }
document.addEventListener('submit', async event => {
  const form = event.target;
  if (!form.dataset.form) return;
  event.preventDefault();
  if (form.dataset.submitting === 'true') return;
  form.dataset.submitting = 'true';
  const message = $('.form-msg', form);
  const buttons = [...form.querySelectorAll('button[type="submit"],button:not([type])')];
  buttons.forEach(button => { button.disabled = true; button.dataset.originalText ||= button.textContent; });
  if (message) message.innerHTML = '<span class="spinner small-spinner"></span> Working…';
  try {
    if (form.dataset.form === 'auth') {
      const values = Object.fromEntries(new FormData(form));
      const mode = values.mode; delete values.mode;
      user = await api(`/api/${mode === 'login' ? 'login' : 'register'}`, jsonOptions(values));
      go('dashboard');
      return;
    }
    if (form.dataset.form === 'report') {
      const result = await api('/api/reports',{method:'POST',body:new FormData(form)});
      reportSubmissionKey = null;
      form.reset(); bindFileName();
      if (message) message.textContent = result.reused ? result.message : `Report saved. ${result.matches_created.length} potential AI match(es) were created after comparison.`;
      if (!result.reused) showMessage(`Report saved. ${result.matches_created.length} potential match(es) created.`);
      return;
    }
    if (form.dataset.form === 'verify') {
      const answer = new FormData(form).get('answer');
      const result = await api(`/api/matches/${form.dataset.id}/verify`,jsonOptions({answer}));
      showMessage(result.message);
      await render(); return;
    }
    if (form.dataset.form === 'recovery') {
      const values = Object.fromEntries(new FormData(form));
      values.proposed_time = new Date(values.proposed_time).toISOString();
      await api(`/api/matches/${form.dataset.id}/recovery`,jsonOptions(values));
      showMessage('Recovery plan sent to the other participant.'); await render();
    }
  } catch (error) {
    if (message) message.textContent = error.message;
    else showMessage(error.message);
  } finally {
    form.dataset.submitting = 'false';
    buttons.forEach(button => { button.disabled = false; });
  }
});
document.addEventListener('click', async event => {
  const button = event.target.closest('[data-action]');
  if (!button || button.disabled) return;
  const action = button.dataset.action;
  if (action === 'menu') {
    const sidebar = $('#sidebar'); const opened = sidebar?.classList.toggle('mobile-open');
    button.setAttribute('aria-expanded', String(Boolean(opened))); return;
  }
  if (action === 'retry') { await render(); return; }
  button.disabled = true;
  const id = button.dataset.id;
  try {
    if (action === 'logout') { await api('/api/logout',{method:'POST'}); user = null; go('home'); return; }
    if (action === 'read-notice') { await api(`/api/notifications/${id}/read`,{method:'POST'}); await render(); return; }
    let url, body = {};
    if (action === 'claim-accept' || action === 'claim-decline') { url = `/api/matches/${id}/review`; body = {decision:action === 'claim-accept' ? 'accept' : 'decline'}; }
    else if (action === 'recovery-accept' || action === 'recovery-decline') { url = `/api/matches/${id}/recovery/decision`; body = {decision:action === 'recovery-accept' ? 'accept' : 'decline'}; }
    else if (action === 'complete') url = `/api/matches/${id}/recovery/complete`;
    else if (action === 'staff-approve' || action === 'staff-decline') { url = `/api/admin/recoveries/${id}/decision`; body = {decision:action === 'staff-approve' ? 'accept' : 'decline'}; }
    else if (action === 'admin-close' || action === 'admin-open') { url = `/api/admin/reports/${id}/status`; body = {status:action === 'admin-close' ? 'closed' : 'open'}; }
    else return;
    await api(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    showMessage('Update saved.'); await render();
  } catch (error) { showMessage(error.message); button.disabled = false; }
});
window.addEventListener('hashchange', render);
(async () => {
  try { user = await api('/api/me'); if (['home','login','register'].includes(currentRoute())) location.hash = '#/dashboard'; }
  catch { user = null; }
  await render();
})();
