/* Game Intelligence workbench. Native browser APIs, no runtime dependencies. */
'use strict';

const $ = (selector, root = document) => root.querySelector(selector);
const main = $('#main');
const state = {
  projects: [], projectId: '', workspace: null, adapters: [], view: 'overview',
  mechanismTab: 'mechanisms', evidenceQuery: '', evidenceKind: '', knowledgeQuery: '',
  suggestions: [], generation: 0, toastTimer: null,
};
const views = {
  overview: ['研究概览', 'overview', '从一个问题出发，让观察、假设与验证相互连接。'],
  evidence: ['证据资料', 'files', '保存原始资料和可复核的位置，让结论有据可查。'],
  mechanisms: ['机制与假设', 'network', '拆出游戏如何运转，保留替代解释和待验证的部分。'],
  experiments: ['实验验证', 'flask', '用明确的输入与预期检查规则，区分模型仿真和实际观察。'],
  adapters: ['工具接入', 'plug', '按研究需要调用工具，每次执行都保留结果与限制。'],
  knowledge: ['机制知识库', 'library', '跨研究检索机制，复用证据与实验方法。'],
  reports: ['研究报告', 'report', '将机制、证据、实验和未知项整理为可交接的研究包。'],
};
const labels = {
  observed: '直接观察', recovered: '静态恢复', inferred: '推断', unknown: '未知',
  untested: '待验证', supported: '获得支持', contradicted: '发现反例', inconclusive: '证据不足',
  open: '待检验', planned: '待运行', completed: '已完成', failed: '失败',
  succeeded: '成功', blocked: '未执行', available: '可使用', unavailable: '未就绪',
  note: '研究笔记', source: '原始资料', observation: '观察记录', artifact: '文件材料',
  simulation: '模型仿真', trace: '操作轨迹', transition: '状态转换', probability: '概率仿真',
  economy: '经济仿真', web: '网页 / H5', android: 'Android', unity: 'Unity', godot: 'Godot',
  desktop: '桌面游戏', other: '其他', local: '本地分析', model: '模型分析',
};
const paths = {
  overview: ['M3 3h7v7H3z', 'M14 3h7v7h-7z', 'M3 14h7v7H3z', 'M14 14h7v7h-7z'],
  files: ['M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z', 'M14 2v6h6', 'M8 13h8', 'M8 17h5'],
  network: ['M12 3v5', 'M5 16v-4h14v4', 'M12 8v4', 'M9 2h6v5H9z', 'M2 16h6v5H2z', 'M16 16h6v5h-6z'],
  flask: ['M9 3h6', 'M10 3v6l-6 10a2 2 0 0 0 2 3h12a2 2 0 0 0 2-3L14 9V3', 'M8 15h8'],
  plug: ['M8 3v5', 'M16 3v5', 'M6 8h12v3a6 6 0 0 1-12 0V8z', 'M12 17v5'],
  library: ['M4 3v18', 'M8 3v18', 'M12 5v16', 'M16 3l4 17'],
  report: ['M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z', 'M14 2v6h6', 'M8 17v-3', 'M12 17v-6', 'M16 17v-2'],
  arrow: ['M5 12h14', 'm13 6 6 6-6 6'],
  upload: ['M12 16V3', 'm7 8 5-5 5 5', 'M4 16v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4'],
  download: ['M12 3v13', 'm7 11 5 5 5-5', 'M4 17v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3'],
  plus: ['M12 5v14', 'M5 12h14'],
  close: ['m6 6 12 12', 'M18 6 6 18'],
  check: ['m5 12 4 4L19 6'],
  search: ['M21 21l-4.5-4.5', 'M19 10a9 9 0 1 1-18 0 9 9 0 0 1 18 0'],
  refresh: ['M20 7v5h-5', 'M4 17v-5h5', 'M6 6a8 8 0 0 1 14 6', 'M18 18A8 8 0 0 1 4 12'],
  shield: ['M12 2 3 6v6c0 5 9 10 9 10s9-5 9-10V6z', 'm8 12 3 3 5-6'],
  clock: ['M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0', 'M12 6v6l4 2'],
  spark: ['m12 2 2.5 7.5L22 12l-7.5 2.5L12 22l-2.5-7.5L2 12l7.5-2.5z'],
  edit: ['m16 3 5 5', 'M4 20l1-6L16 3a2 2 0 0 1 3 0l2 2a2 2 0 0 1 0 3L10 19z'],
  info: ['M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0', 'M12 11v6', 'M12 7v.01'],
  play: ['m8 4 13 8-13 8z'],
  code: ['m8 6-6 6 6 6', 'm16 6 6 6-6 6', 'm14 3-4 18'],
  folder: ['M3 5h6l2 2h10v13H3z'],
  external: ['M15 3h6v6', 'M10 14 21 3', 'M21 14v6H3V3h7'],
};

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs)) {
    if (value === null || value === undefined || value === false) continue;
    if (key === 'class') node.className = value;
    else if (key === 'text') node.textContent = String(value);
    else if (key.startsWith('on') && typeof value === 'function') node.addEventListener(key.slice(2).toLowerCase(), value);
    else if (key === 'value') node.value = value;
    else if (key === 'checked' || key === 'selected' || key === 'disabled' || key === 'required' || key === 'autofocus') node[key] = value;
    else node.setAttribute(key, value === true ? '' : String(value));
  }
  for (const child of children.flat(Infinity)) {
    if (child !== null && child !== undefined && child !== false) node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}
function icon(name, size = 18) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const [k, v] of Object.entries({viewBox:'0 0 24 24', width:size, height:size, fill:'none', stroke:'currentColor', 'stroke-width':'1.65', 'stroke-linecap':'round', 'stroke-linejoin':'round', 'aria-hidden':'true', focusable:'false'})) svg.setAttribute(k, v);
  for (const d of paths[name] || paths.files) { const p = document.createElementNS(svg.namespaceURI, 'path'); p.setAttribute('d', d); svg.append(p); }
  return svg;
}
const textOf = value => value === undefined || value === null ? '' : typeof value === 'object' ? JSON.stringify(value, null, 2) : String(value);
const shortId = id => String(id || '').slice(0, 10);
function date(value) { if (!value) return '—'; const d = new Date(value); return Number.isNaN(d.getTime()) ? String(value) : d.toLocaleString('zh-CN', {month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false}); }
function badge(value, override = '') {
  const green = ['supported','succeeded','completed','available'];
  const red = ['contradicted','failed'];
  const yellow = ['inferred','untested','open','planned','blocked'];
  const color = green.includes(value) ? 'green' : red.includes(value) ? 'red' : yellow.includes(value) ? 'yellow' : ['observed','recovered','observation','trace'].includes(value) ? 'blue' : 'gray';
  return el('span', {class:`badge ${color}`}, override || labels[value] || value || '未记录');
}
function button(label, handler, variant = '', iconName = '') {
  return el('button', {type:'button', class:`button ${variant}`, onClick:async event => {
    const b = event.currentTarget;
    if (b.disabled) return;
    try { await handler(event); } catch (error) { toast(error.message || '操作失败，请重试。', true); }
  }}, iconName ? icon(iconName, 15) : null, label);
}
function linkButton(label, view, variant = '', iconName = '') {
  return el('a', {href:`#${view}`, class:`button ${variant}`}, iconName ? icon(iconName, 15) : null, label);
}
function notice(message, tone = '') { return el('div',{class:`notice ${tone}`},icon('info',16),el('p',{},message)); }
function loading(message = '正在读取…') { return el('div',{class:'inline-loading'},el('span',{class:'spinner','aria-hidden':'true'}),message); }
function toast(message, failed = false) {
  const region = $('#toast-region'); clearTimeout(state.toastTimer);
  region.replaceChildren(el('div',{class:`toast${failed?' error':''}`},icon(failed?'info':'check',17),message));
  state.toastTimer = setTimeout(() => region.replaceChildren(), failed ? 9000 : 4500);
}
async function busy(b, task) {
  if (b) { b.disabled = true; b.setAttribute('aria-busy','true'); }
  try { return await task(); } finally { if (b?.isConnected) { b.disabled=false; b.removeAttribute('aria-busy'); } }
}
async function api(path, options = {}) {
  const controller = new AbortController(); const timeout = setTimeout(() => controller.abort(), options.timeout || 120000);
  try {
    const response = await fetch(path,{method:options.method || 'GET',headers:{Accept:'application/json','X-Requested-With':'GameIntelligence',...(options.body!==undefined?{'Content-Type':'application/json'}:{})},body:options.body!==undefined?JSON.stringify(options.body):undefined,signal:controller.signal,cache:'no-store'});
    const isJson = response.headers.get('content-type')?.includes('application/json');
    const result = isJson ? await response.json() : await response.text();
    if (!response.ok) throw new Error(result?.error?.message || result?.error || `请求失败（${response.status}）`);
    return result;
  } catch (error) {
    if (error.name==='AbortError') throw new Error('操作超时。工具可能仍在执行，请刷新运行记录确认后再重试。');
    if (error instanceof TypeError) throw new Error('无法连接本地服务，请确认 Game Intelligence 仍在运行。');
    throw error;
  } finally { clearTimeout(timeout); }
}
function projectPath(suffix='') { if (!state.projectId) throw new Error('请先选择或新建一个研究项目。'); return `/api/projects/${encodeURIComponent(state.projectId)}${suffix}`; }
function rememberProject(id) { try { localStorage.setItem('gi.project',id); } catch (_) { /* storage is optional */ } }
function storedProject() { try { return localStorage.getItem('gi.project') || ''; } catch (_) { return ''; } }
function errorCard(error, retry) { return el('div',{class:'card error-card'},el('h2',{},'暂时无法完成读取'),el('p',{},error.message || String(error)),button('重新读取',retry,'','refresh')); }
function heading(actions=[]) {
  const [title,,description] = views[state.view];
  return el('div',{class:'page-heading'},el('div',{},el('div',{class:'eyebrow'},'RESEARCH WORKSPACE'),el('h1',{},title),el('p',{},description)),actions.length?el('div',{class:'heading-actions'},actions):null);
}
function card(title, subtitle, body, action = null, iconName='') {
  return el('section',{class:'card'},el('div',{class:'card-header'},el('div',{class:'card-title-group'},iconName?el('span',{class:'card-icon'},icon(iconName,17)):null,el('div',{},el('h2',{},title),subtitle?el('p',{},subtitle):null)),action),el('div',{class:'card-body'},body));
}
function emptyState(title,description,actions=[],iconName='folder') {
  return el('div',{class:'empty-state'},el('span',{class:'empty-icon'},icon(iconName,26)),el('h2',{},title),el('p',{},description),actions.length?el('div',{class:'empty-actions'},actions):null);
}
function refreshNavigation() {
  const nav = $('#navigation');
  const children=[el('p',{class:'nav-section'},'研究工作流')];
  for (const [name,[title,iconName]] of Object.entries(views)) {
    if (name==='knowledge') children.push(el('p',{class:'nav-section'},'沉淀与交付'));
    const count = name==='evidence'?state.workspace?.evidence?.length:name==='mechanisms'?state.workspace?.mechanisms?.length:null;
    children.push(el('a',{href:`#${name}`,class:`nav-link${state.view===name?' active':''}`,'aria-current':state.view===name?'page':null},icon(iconName,17),el('span',{},title),count?el('span',{class:'nav-count'},count):null));
  }
  nav.replaceChildren(...children);
  const select = $('#project-select');
  select.replaceChildren(...(state.projects.length?state.projects.map(p=>el('option',{value:p.id,selected:p.id===state.projectId},p.name)): [el('option',{value:''},'还没有研究项目')]));
  select.disabled = !state.projects.length;
}
async function refreshWorkspace(render=true) {
  if (state.projectId) state.workspace = await api(projectPath('/workspace'));
  else state.workspace = null;
  refreshNavigation();
  if (render) await renderView();
}
async function loadProjects(selectId='') {
  state.projects = (await api('/api/projects')).items || [];
  const preferred = selectId || state.projectId || storedProject();
  state.projectId = state.projects.some(p=>p.id===preferred) ? preferred : (state.projects[0]?.id || '');
  if (state.projectId) rememberProject(state.projectId);
  await refreshWorkspace();
}
async function selectProject(id, nextView='') {
  state.projectId=id; state.suggestions=[]; rememberProject(id);
  if (nextView) { state.view=nextView; history.replaceState(null,'',`#${nextView}`); }
  await refreshWorkspace();
}
async function createDemo(event) {
  await busy(event?.currentTarget,async()=>{const result=await api('/api/demo',{method:'POST',body:{}}); await loadProjects(result.project_id); toast('原创示例已创建。所有数据独立保存在这个研究项目中。');});
}

function renderWelcome() {
  const board=el('div',{class:'welcome-visual','aria-hidden':'true'},el('div',{class:'visual-board'},el('div',{class:'visual-board-title'},'MECHANISM NOTES',icon('network',17)),el('div',{class:'visual-board-line yellow'}),el('div',{class:'visual-board-line'}),el('div',{class:'visual-board-line short'}),el('div',{class:'visual-board-blocks'},el('i'),el('i'),el('i'))),el('div',{class:'visual-note'},'观察 → 假设 → 验证'));
  const welcome=el('section',{class:'welcome'},el('div',{},el('div',{class:'eyebrow'},'A WORKSPACE FOR UNDERSTANDING GAMES'),el('h2',{},'从一个好问题，',el('br'),'开始理解一款游戏。'),el('p',{},'导入代码、资料和观察记录，整理游戏机制，设计可复核的实验。研究过程与结论一起保存。'),el('div',{class:'empty-actions'},button('新建第一个研究',()=>projectDialog(),'primary','plus'),button('打开原创示例',createDemo,'','play')),el('p',{class:'welcome-note'},'核心功能在本地运行，无需配置模型或付费账号。')),board);
  main.append(welcome,el('div',{class:'section-header'},el('h2',{},'一条完整的研究路径'),el('small',{},'每一步都保留依据')),
    el('div',{class:'workflow'},...[
      ['01','收集证据','导入源文件，保存录屏位置与观察。','files'],
      ['02','拆解机制','把规则、状态与数值变成可核对的记录。','network'],
      ['03','验证假设','运行模型实验，用实际观察检验预测。','flask'],
      ['04','沉淀研究','导出报告，并将机制加入可检索的知识库。','report'],
    ].map(([n,title,description,i])=>el('div',{class:'workflow-step'},el('span',{class:'workflow-number'},n),el('h3',{},title),el('p',{},description),el('div',{class:'workflow-bottom'},'从证据到结论',icon(i,16))))));
}

async function renderView() {
  const generation = ++state.generation;
  refreshNavigation();
  $('#breadcrumb-title').textContent=views[state.view][0];
  document.title=`${views[state.view][0]} · Game Intelligence`;
  const actions=[];
  if (state.workspace && state.view==='overview') actions.push(button('编辑研究',()=>projectDialog(state.workspace.project),'','edit'),linkButton('导出报告','reports','','download'));
  if (state.workspace && state.view==='evidence') actions.push(button('添加记录',()=>evidenceDialog(),'','plus'),button('导入资料',()=>importDialog(),'primary','upload'));
  if (state.workspace && state.view==='mechanisms') actions.push(button('本地提取',analyzeLocal,'','spark'),button('模型分析',()=>modelDialog(),'','code'),button('添加机制',()=>mechanismDialog(),'primary','plus'));
  if (state.workspace && state.view==='experiments') actions.push(button('新建实验',()=>experimentDialog(),'primary','plus'));
  if (state.view==='adapters') actions.push(button('刷新状态',async()=>renderView(),'','refresh'));
  if (state.workspace && state.view==='reports') actions.push(button('检查证据完整性',checkIntegrity,'','shield'));
  main.replaceChildren(heading(actions));
  if (!state.workspace && !['adapters','knowledge'].includes(state.view)) { renderWelcome(); return; }
  try {
    if (state.view==='overview') await renderOverview(generation);
    else if (state.view==='evidence') renderEvidence();
    else if (state.view==='mechanisms') await renderMechanisms(generation);
    else if (state.view==='experiments') await renderExperiments(generation);
    else if (state.view==='adapters') await renderAdapters(generation);
    else if (state.view==='knowledge') await renderKnowledge(generation);
    else if (state.view==='reports') await renderReports(generation);
  } catch (error) { if (generation===state.generation) main.append(errorCard(error,()=>renderView())); }
}

async function renderOverview(generation) {
  const w=state.workspace,p=w.project,evidence=w.evidence||[],mechanisms=w.mechanisms||[],experiments=w.experiments||[],runs=w.runs||[];
  const verified=mechanisms.filter(m=>m.validation_status==='supported').length;
  const art=el('div',{class:'banner-art','aria-hidden':'true'},el('div',{class:'art-square a'},icon('network',26)),el('div',{class:'art-square b'},icon('flask',24)),el('div',{class:'art-square c'}));
  main.append(el('section',{class:'card research-banner'},el('div',{},el('div',{class:'eyebrow'},'CURRENT RESEARCH'),el('h2',{},p.name),el('p',{class:'research-question'},p.question||'尚未填写研究问题。编辑研究，明确这次要回答什么。'),el('div',{class:'project-meta'},el('span',{class:'meta-tag'},p.game||'未标注游戏'),el('span',{class:'meta-tag'},labels[p.platform]||p.platform||'未标注平台'),p.version?el('span',{class:'meta-tag'},`版本 ${p.version}`):null,el('span',{class:'subtle'},`更新于 ${date(p.updated_at||p.created_at)}`),p.version==='fixture-v1'?el('a',{class:'button small',href:'/fixture/index.html',target:'_blank',rel:'noopener'},'打开原创样例',icon('external',12)):null)),art));
  main.append(el('div',{class:'stats-grid'},...[
    ['证据资料',evidence.length,'原始输入与观察记录','files'],
    ['机制记录',mechanisms.length,`${mechanisms.filter(m=>m.evidence_status==='unknown').length} 项仍缺少依据`,'network'],
    ['验证实验',experiments.length,`${experiments.filter(x=>x.status==='completed').length} 项已运行`,'flask'],
    ['观察支持',verified,'由实际观察实验提供支持','shield'],
  ].map(([label,value,detail,i])=>el('div',{class:'stat-card'},el('span',{class:'stat-label'},label),el('span',{class:'stat-icon'},icon(i,19)),el('strong',{class:'stat-value'},value),el('span',{class:'stat-detail'},detail)))));
  main.append(el('div',{class:'section-header'},el('h2',{},'研究进程'),el('small',{},'按问题需要往返推进')));
  const steps=[['evidence','01','收集证据','导入资料并标记观察位置。',evidence.length>0,`${evidence.length} 份资料`],['mechanisms','02','建立机制','把已知规则与推断分开记录。',mechanisms.length>0,`${mechanisms.length} 项机制`],['experiments','03','检验假设','运行实验，留下结果与反例。',experiments.some(x=>x.status==='completed'),`${experiments.filter(x=>x.status==='completed').length} 项完成`],['reports','04','整理交付','保留未知项，生成可复核研究包。',false,'查看报告']];
  main.append(el('div',{class:'workflow'},...steps.map(([view,n,title,desc,complete,status])=>el('a',{href:`#${view}`,class:`workflow-step${complete?' complete':''}`},el('span',{class:'workflow-number'},n),el('h3',{},title),el('p',{},desc),el('div',{class:'workflow-bottom'},status,icon(complete?'check':'arrow',14))))));
  const next=el('div',{},loading('正在整理下一步…'));
  const recent=el('div',{},...runs.slice().reverse().slice(0,5).map(r=>el('div',{class:'timeline-row'},el('span',{class:`timeline-dot ${r.status}`}),el('div',{class:'timeline-content'},el('h3',{},operationName(r.operation)),el('p',{},`${labels[r.provider]||r.provider||'本地'} · ${date(r.finished_at||r.started_at||r.created_at)}`)),badge(r.status))));
  if (!runs.length) recent.append(el('p',{class:'mini-empty'},'运行分析或实验后，执行记录会显示在这里。'));
  main.append(el('div',{class:'two-columns'},card('下一步建议','由当前证据与待检验问题生成',next,linkButton('查看实验','experiments','ghost small'),'spark'),card('最近执行','成功、失败和阻塞均保留记录',recent,null,'clock')));
  try { const result=await api(projectPath('/plan')); if (generation!==state.generation) return; const items=planItems(result); next.replaceChildren(...items.slice(0,4).map((item,i)=>el('div',{class:'insight-row'},el('span',{class:'insight-marker'},String(i+1).padStart(2,'0')),el('div',{},el('h3',{},item.title||item.name||item.action||'补充证据'),el('p',{},item.description||item.reason||item.question||textOf(item)))))); if (!items.length) next.append(el('p',{class:'mini-empty'},'已有资料已整理。可继续添加新观察，或导出当前研究。')); }
  catch (error) { next.replaceChildren(el('p',{class:'mini-empty'},error.message)); }
}
function operationName(value) {
  const map={analyze:'提取候选机制',analysis:'提取候选机制',experiment:'运行验证实验',run_experiment:'运行验证实验',import:'导入资料',import_file:'导入资料',playwright:'浏览器观察',model:'模型辅助分析'};
  if(String(value||'').startsWith('experiment:'))return `${labels[String(value).slice(11)]||'验证'}实验`;
  return map[value] || String(value||'工具执行').replace(/^adapter[:_]/,'工具：');
}
function planItems(result) { if (Array.isArray(result)) return result; return result.items||result.suggestions||result.actions||result.experiments||result.plan||[]; }

function renderEvidence() {
  const list=state.workspace.evidence||[];
  if (!list.length) {main.append(emptyState('还没有证据资料','可以导入源码、配置、数据文件，或先记录一次实际观察。',[button('导入资料',()=>importDialog(),'primary','upload'),button('添加观察',()=>evidenceDialog('observation'),'','plus')],'files')); return;}
  const search=el('input',{type:'search',placeholder:'搜索标题、来源或内容…','aria-label':'搜索证据资料',value:state.evidenceQuery});
  const filter=el('select',{class:'filter-select','aria-label':'按资料类型筛选'},el('option',{value:''},'全部类型'),...['note','source','observation','artifact','simulation','trace'].map(x=>el('option',{value:x,selected:state.evidenceKind===x},labels[x])));
  const target=el('div');
  const update=()=>{
    const query=state.evidenceQuery.toLocaleLowerCase();
    const items=list.filter(e=>(!state.evidenceKind||e.kind===state.evidenceKind)&&(!query||[e.title,e.source_uri,e.content,e.locator].some(x=>String(x||'').toLocaleLowerCase().includes(query))));
    if (!items.length) {target.replaceChildren(emptyState('没有匹配的资料','换一个关键词，或清除类型筛选。',[],'search'));return;}
    const rows = items.map(e => {
      const fileCell = el('div', {class:'table-file'},
        el('span', {class:'type-icon'}, icon(e.kind==='simulation'?'flask':e.kind==='trace'?'play':'files',17)),
        el('div', {},
          el('button', {class:'text-button table-title',type:'button',onClick:()=>evidenceDetail(e)}, e.title),
          el('p', {class:'table-subtitle'}, e.locator||e.source_uri||'本地记录')));
      return el('tr', {},
        el('td', {}, fileCell), el('td', {}, badge(e.kind)),
        el('td', {}, el('span', {class:'hash-short'}, e.sha256?`${e.sha256.slice(0,12)}…`:'—')),
        el('td', {class:'subtle nowrap'}, date(e.created_at)),
        el('td', {}, el('button', {class:'icon-button',type:'button','aria-label':`查看 ${e.title}`,onClick:()=>evidenceDetail(e)}, icon('arrow',16))));
    });
    const table = dataTable('当前研究的证据资料',['资料名称','类型','内容哈希','添加时间','操作'],rows);
    target.replaceChildren(el('div', {class:'card table-card'}, table,
      el('div', {class:'table-footer'}, `${items.length} 份资料 · 内容不可原位修改，补充与更正请新增记录`)));
  };
  search.addEventListener('input',()=>{state.evidenceQuery=search.value;update();}); filter.addEventListener('change',()=>{state.evidenceKind=filter.value;update();});
  main.append(el('div',{class:'toolbar'},el('div',{class:'search-box'},icon('search',16),search),el('div',{class:'toolbar-controls'},filter,button('核验完整性',checkIntegrity,'ghost small','shield'))),target);update();
}

async function renderMechanisms(generation) {
  const tabs=el('div',{class:'view-tabs'},...['mechanisms','hypotheses'].map(x=>el('button',{type:'button',class:`view-tab${state.mechanismTab===x?' active':''}`,'aria-pressed':state.mechanismTab===x,onClick:()=>{state.mechanismTab=x;renderView();}},x==='mechanisms'?`机制记录 · ${state.workspace.mechanisms.length}`:`竞争性假设 · ${state.workspace.hypotheses.length}`)));
  main.append(tabs);
  if (state.mechanismTab==='hypotheses') {renderHypotheses();return;}
  if (state.suggestions.length) {
    const pending=el('section',{class:'suggestions-panel'},notice('以下为候选建议。请检查引用与描述后采纳；提取结果不会自动成为已验证结论。'));
    state.suggestions.forEach((s,i)=>pending.append(el('div',{class:'suggestion-card'},el('h3',{},s.name||'候选机制'),el('p',{},s.description||''),el('div',{class:'record-bottom'},el('span',{class:'subtle'},`${(s.evidence_ids||[]).length} 条引用 · 待人工核对`),button('检查并采纳',()=>mechanismDialog(null,s,i),'small','plus')))));
    main.append(pending);
  }
  const mechanisms=state.workspace.mechanisms||[];
  if (!mechanisms.length) {main.append(emptyState('将观察整理为机制','记录核心循环、状态变化、经济数值或内容结构。没有依据的部分可以明确保留为未知。',[button('添加机制',()=>mechanismDialog(),'primary','plus'),button('提取候选机制',analyzeLocal,'','spark')],'network'));return;}
  const cards=mechanisms.map(m=>el('article',{class:'card mechanism-card'},
    el('div',{class:'record-top'},
      el('div',{},el('p',{class:'record-kicker'},m.category||'未分类'),el('h2',{class:'record-title'},m.name)),
      badge(m.validation_status||'untested')),
    el('p',{class:'record-description'},m.description||'暂无描述。'),
    el('div',{class:'record-tags'},badge(m.evidence_status),el('span',{class:'subtle'},`${(m.evidence_ids||[]).length} 条证据`)),
    el('div',{class:'record-bottom'},
      button('详情与编辑',()=>mechanismDialog(m),'ghost small','edit'),
      button('建立假设',()=>hypothesisDialog(m.id),'small','plus'))));
  main.append(el('div',{class:'card-grid'},...cards));
  main.append(el('div',{class:'spacer'}),notice('“直接观察 / 静态恢复 / 推断”描述依据的来源；“获得支持”只表示已记录的观察实验支持当前检查项，不代表机制在所有情境下成立。','neutral'));
}
function renderHypotheses() {
  main.append(el('div',{class:'toolbar'},el('p',{class:'info-note'},'把解释写成可被反例推翻的预测。'),button('添加假设',()=>hypothesisDialog(),'primary small','plus')));
  const hypotheses=state.workspace.hypotheses||[];
  if (!hypotheses.length) { main.append(emptyState('为关键机制提出一个可检验的解释','列出替代解释，并写明什么观察能够区分这些解释。',[button('添加假设',()=>hypothesisDialog(),'primary','plus')],'spark'));return; }
  hypotheses.forEach(h=>{
    const m=state.workspace.mechanisms.find(x=>x.id===h.mechanism_id);
    main.append(el('article',{class:'card hypothesis-card'},el('div',{class:'record-top'},el('h2',{class:'record-title'},h.statement),badge(h.status)),el('p',{class:'hypothesis-links'},`关联机制：${m?.name||'未关联'} · ${(h.evidence_ids||[]).length} 条证据`),h.alternatives?.length?el('ul',{class:'hypothesis-alternatives'},...h.alternatives.map(a=>el('li',{},a))):el('p',{class:'info-note'},'尚未列出替代解释。'),el('div',{class:'record-bottom'},el('span',{class:'subtle'},`${(h.predictions||[]).length} 条预测`),button('设计实验',()=>experimentDialog(null,h.mechanism_id,h.id),'small','flask'))));
  });
}
async function analyzeLocal(event) { await busy(event?.currentTarget,async()=>{ const result=await api(projectPath('/analyze'),{method:'POST',body:{provider:'local'}});state.suggestions=result.suggestions||result.output?.suggestions||[];state.mechanismTab='mechanisms';state.view='mechanisms';history.replaceState(null,'','#mechanisms');await refreshWorkspace();toast(state.suggestions.length?`已提取 ${state.suggestions.length} 项候选，请核对后采纳。`:'已完成本地分析，当前材料没有可提取的候选机制。');}); }
async function modelDialog() {
  const configuration=await api('/api/model');
  if(!configuration.available){
    modal('模型辅助分析',el('div',{},notice(configuration.reason||'模型尚未配置。'),el('p',{class:'info-note'},'在启动服务的环境中设置模型端点与名称。密钥只从进程环境读取，工作台不会保存或显示密钥。核心研究功能无需模型即可使用。'),el('pre',{class:'content-block code'},'GI_MODEL_BASE_URL\nGI_MODEL_NAME\nGI_MODEL_API_KEY（远程服务需要）'),el('div',{class:'spacer'}),el('a',{class:'button',href:'https://github.com/siskosun/Game-Intelligence#模型辅助分析',target:'_blank',rel:'noopener noreferrer'},'查看配置文档',icon('external',14))));
    return;
  }
  const errorMessage=el('div',{class:'form-error',role:'alert'});
  const content=el('div',{},errorMessage,notice(`将本研究的基本信息与证据文本发送给已配置的${configuration.local?'本机':'远程'}模型 ${configuration.model||''}。单份材料和总文本有长度限制；原始附件不会完整上传。`),el('p',{class:'info-note'},'模型只返回待核对的机制建议，不会直接采纳结论或执行工具。你可以先在“证据资料”中检查将被分析的文本。'));
  let dialog;
  const run=button('发送文本并分析',async event=>{await busy(event.currentTarget,async()=>{
    try{
      const result=await api(projectPath('/analyze'),{method:'POST',body:{provider:'model'}});
      state.suggestions=result.suggestions||[];state.mechanismTab='mechanisms';await refreshWorkspace();dialog.close();toast(`已收到 ${state.suggestions.length} 项模型建议，请核对引用后采纳。`);
    }catch(error){await refreshWorkspace();errorMessage.textContent=error.message;}
  });},'primary','spark');
  dialog=modal('确认模型辅助分析',content,{footer:[button('取消',()=>dialog.close()),run]});
}

async function renderExperiments(generation) {
  main.append(notice('状态转换、概率与经济实验验证的是你声明的模型。要验证真实游戏，请选择观察对照，并引用实际记录中的结果。','neutral'));
  const plans=el('div',{},loading('正在读取实验建议…'));
  main.append(el('div',{class:'section-header'},el('h2',{},'下一次应该观察什么'),el('small',{},'优先补齐能改变判断的证据')),plans);
  const experiments=state.workspace.experiments||[];
  main.append(el('div',{class:'section-header'},el('h2',{},'实验记录'),el('small',{},`${experiments.length} 项实验`)));
  if (!experiments.length) main.append(emptyState('用一个实验，回答一个问题','选择状态转换、概率、经济或观察对照，从清晰的输入和预期开始。',[button('新建实验',()=>experimentDialog(),'primary','flask')],'flask'));
  else main.append(el('div',{class:'card-grid'},...experiments.map(experimentCard)));
  try{const result=await api(projectPath('/plan'));if(generation!==state.generation)return;const items=planItems(result);plans.replaceChildren(...items.slice(0,4).map((item,i)=>el('article',{class:'plan-card'},el('span',{class:'plan-number'},i+1),el('div',{},el('h3',{},item.title||item.name||item.action||'补充观察'),el('p',{},item.description||item.reason||item.question||textOf(item))),button('设计实验',()=>experimentDialog(item,item.mechanism_id,item.hypothesis_id),'small'))));if(!items.length)plans.append(el('p',{class:'mini-empty'},'当前没有额外建议。可针对边界条件继续设计实验。'));}catch(error){plans.replaceChildren(el('p',{class:'info-note'},error.message));}
}
function experimentCard(e) {
  const m=state.workspace.mechanisms.find(x=>x.id===e.mechanism_id);
  const result=e.result;
  const box=el('article',{class:'card mechanism-card'},el('div',{class:'record-top'},el('div',{},el('p',{class:'record-kicker'},labels[e.kind]||e.kind),el('h2',{class:'record-title'},e.name)),badge(e.status)),el('p',{class:'record-description'},`关联机制：${m?.name||'独立实验'}`));
  if(result && Object.keys(result).length) {
    const metrics=Object.entries(result.metrics||{}).filter(([,v])=>v!==null&&typeof v!=='object').slice(0,3);
    box.append(el('div',{class:`run-result${e.status==='failed'?' failed':''}`},el('div',{class:'inline-wrap'},badge(result.verdict),el('span',{class:'subtle'},result.provenance==='observation'?'依据实际观察':'声明模型的仿真结果')),el('p',{},result.summary||''),metrics.length?el('div',{class:'metrics-grid'},...metrics.map(([key,value])=>el('div',{class:'metric-box'},el('strong',{},typeof value==='number'?Number(value.toFixed(5)).toLocaleString('zh-CN'):String(value)),el('span',{},metricLabel(key))))):null));
  }
  box.append(el('div',{class:'record-bottom'},button('查看定义',()=>experimentDetail(e),'ghost small','code'),button(e.status==='completed'?'再次运行':'运行实验',event=>runExperiment(e,event),'small'+(e.status==='completed'?'':' primary'),'play')));
  return box;
}
function metricLabel(key){const map={passed:'通过检查',failed:'失败检查',total:'检查总数',trials:'模拟次数',seed:'随机种子',observed_probability:'模拟频率',expected_probability:'预期概率',expected_value:'理论期望',sample_mean:'模拟均值',steps:'步数',runs:'运行次数',mean_final_balance:'平均期末余额',minimum_balance:'最低余额',final_state:'最终状态',checks_passed:'检查通过',checks_total:'检查数量'};return map[key]||key;}
async function runExperiment(e,event){await busy(event?.currentTarget,async()=>{try{const result=await api(`/api/experiments/${encodeURIComponent(e.id)}/run`,{method:'POST',body:{}});await refreshWorkspace();const status=result.run?.status;toast(status==='failed'?(result.run?.error?.message||'实验失败，已保存执行记录。'):status==='blocked'?'实验未执行，请检查依赖或输入。':'实验已完成，结果和证据已保存。',status==='failed'||status==='blocked');}catch(error){await refreshWorkspace();throw error;}});}

async function renderAdapters(generation) {
  main.append(notice('工具状态反映当前机器的依赖。工具可启动不等于所有游戏格式均受支持；每次执行的覆盖范围请查看回执。','neutral'));
  const target=el('div',{},loading('正在检查工具…'));main.append(target);
  state.adapters=(await api('/api/adapters')).items||[];if(generation!==state.generation)return;
  target.replaceChildren(el('div',{class:'card-grid'},...state.adapters.map(a=>el('article',{class:'card tool-card'},el('div',{class:'tool-head'},el('span',{class:'card-icon warm'},icon(adapterIcon(a.id),20)),el('div',{},el('h2',{},a.name||a.id),el('p',{class:'subtle'},a.version?`版本 ${a.version}`:a.id)),badge(a.available?'available':'unavailable')),el('p',{class:'tool-description'},a.reason||a.description||(a.available?'当前环境可运行，执行后将保存观察或分析回执。':'当前环境缺少相应依赖。')),el('div',{class:'capabilities'},...(a.capabilities||[]).map(c=>el('span',{},capabilityLabel(c)))),el('div',{class:'tool-foot'},el('span',{class:'subtle'},a.available?'按需运行，不自动调用':'可查看配置要求'),button(a.available?'打开工具':'配置说明',()=>adapterDialog(a),'small'+(a.available?' primary':''),a.available?'play':'info'))))));
  if(!state.adapters.length)target.replaceChildren(emptyState('没有可读取的工具状态','请确认服务正常运行，或刷新页面重试。',[button('刷新状态',()=>renderView(),'','refresh')],'plug'));
  if(state.workspace?.runs?.length){
    main.append(el('div',{class:'section-header'},el('h2',{},'执行回执'),el('small',{},'当前研究')));
    const runs=state.workspace.runs.slice().reverse().slice(0,12);
    const rows=runs.map(r=>el('tr',{},
      el('td',{},operationName(r.operation)),el('td',{class:'subtle'},r.provider||'—'),
      el('td',{},badge(r.status)),el('td',{class:'subtle nowrap'},date(r.finished_at||r.started_at||r.created_at)),
      el('td',{},button('查看回执',()=>jsonDialog('执行回执',r),'ghost small'))));
    main.append(el('div',{class:'card table-card'},dataTable('工具与实验执行回执',['操作','工具','状态','时间','详情'],rows)));
  }
}
function dataTable(caption,headers,rows) {
  return el('div',{class:'table-scroll'},el('table',{},
    el('caption',{class:'visually-hidden'},caption),
    el('thead',{},el('tr',{},...headers.map(t=>el('th',{scope:'col'},t)))),
    el('tbody',{},...rows)));
}
function adapterIcon(id){return /playwright|airtest|browser/.test(id)?'play':/unity|asset/.test(id)?'network':/rea/.test(id)?'code':'files';}
function capabilityLabel(value){const map={screenshots:'截图',actions:'输入操作',trace:'执行轨迹',browser:'浏览器',static_analysis:'静态分析',asset_inventory:'资源清单',image_metadata:'图像元数据',javascript:'JavaScript',inspect:'文件检查',apk:'APK',managed:'.NET',native:'原生程序'};return map[value]||value;}

async function renderKnowledge(generation) {
  const search=el('input',{type:'search','aria-label':'搜索机制知识库',placeholder:'搜索机制、游戏或关键词…',value:state.knowledgeQuery});
  const resultBox=el('div');let timer;
  const update=async()=>{
    const current=search.value;state.knowledgeQuery=current;resultBox.replaceChildren(loading('正在检索…'));
    try{const data=await api(`/api/knowledge?q=${encodeURIComponent(current)}`);if(generation!==state.generation||current!==search.value)return;const items=data.items||[];if(!items.length){resultBox.replaceChildren(emptyState('尚未找到可复用的机制','在研究中保存机制后，它们会出现在这里。已有机制也可以通过关键词检索。',[linkButton('查看当前研究','mechanisms','','network')],'library'));return;}resultBox.replaceChildren(el('p',{class:'info-note'},`${items.length} 条机制记录 · 所有验证状态随原研究保留`),el('div',{class:'spacer'}),el('div',{class:'card-grid'},...items.map(m=>el('article',{class:'card knowledge-card'},el('div',{class:'record-top'},el('div',{},el('p',{class:'record-kicker'},m.category||'未分类'),el('h2',{class:'record-title'},m.name)),badge(m.validation_status||'untested')),el('p',{class:'record-description'},m.description||'暂无描述'),el('div',{class:'record-bottom'},el('span',{class:'knowledge-game'},icon('folder',13),m.game||m.project_name||'未标注游戏'),button('打开研究',async()=>{await selectProject(m.project_id,'mechanisms');},'small','arrow'))))));}catch(error){if(generation===state.generation)resultBox.replaceChildren(errorCard(error,update));}
  };
  search.addEventListener('input',()=>{clearTimeout(timer);timer=setTimeout(update,250);});
  main.append(el('div',{class:'toolbar'},el('div',{class:'search-box'},icon('search',16),search),el('span',{class:'subtle'},'检索全部本地研究')),resultBox);await update();
}

async function renderReports(generation) {
  const preview=el('div',{},loading('正在整理报告…'));
  const formats=[['markdown','Markdown','适合审阅与持续修订','files'],['html','HTML 阅读版','独立打开的完整研究报告','report'],['json','JSON 研究包','结构化机制、证据与实验','code'],['handoff','研发交接包','供原型实验与后续开发使用','network'],['assets_csv','素材清单 CSV','文件与资源对象的可核对清单','files']];
  const exports=el('div',{class:'export-list'},...formats.map(([format,label,desc,i])=>el('a',{class:'export-item',href:projectPath(`/export?format=${format}`),download:''},icon(i,20),el('div',{},el('h3',{},label),el('p',{},desc)),icon('download',14))));
  const w=state.workspace;
  const counts=el('div',{},...[
    ['原始资料与记录',w.evidence.length],['机制与规则',w.mechanisms.length],['竞争性假设',w.hypotheses.length],['验证实验',w.experiments.length],['运行回执',w.runs.length],['仍待验证机制',w.mechanisms.filter(m=>m.validation_status!=='supported').length],
  ].map(([title,count])=>el('div',{class:'coverage-item'},el('span',{},title),el('strong',{},count))));
  main.append(el('div',{class:'report-layout'},card('研究报告预览','以当前证据与实验记录生成',preview,null,'report'),el('div',{},card('导出研究','保留依据，也保留未知',el('div',{},exports,el('p',{class:'download-note'},'导出文件仅包含当前项目。仿真结果保留其模型边界，未验证项会明确列出。'),el('p',{class:'download-note'},'素材清单按文件或资源对象清点；它不代表语义资产数量，制作工时仍为未知。'))),card('研究包内容','来自当前项目的实际记录',counts))));
  const content=await api(projectPath('/export?format=markdown'));if(generation!==state.generation)return;preview.replaceChildren(el('pre',{class:'report-preview'},typeof content==='string'?content:textOf(content)));
}

let modalSequence=0;
function modal(title,content,options={}) {
  const id=`modal-title-${++modalSequence}`;
  const dialog=el('dialog',{class:options.wide?'wide':'','aria-labelledby':id});
  const closeButton=el('button',{type:'button',class:'icon-button','aria-label':'关闭对话框',onClick:()=>dialog.close()},icon('close',18));
  const titleNode=el('h1',{id},title);
  dialog.append(el('div',{class:'dialog-heading'},titleNode,closeButton),el('div',{class:'dialog-content'},content));
  if(options.footer)dialog.append(el('div',{class:'dialog-footer'},options.footer));
  $('#modal-root').append(dialog);
  dialog.addEventListener('close',()=>{dialog.returnValue='';dialog.remove();});
  dialog.showModal();
  return dialog;
}
function formDialog(title,fields,onSubmit,options={}) {
  const form=el('form');
  const error=el('div',{class:'form-error',role:'alert'});
  const grid=el('div',{class:'form-grid'},fields);
  form.append(error,grid);
  const save=el('button',{type:'submit',class:'button primary'},options.submit||'保存');
  let dialog;
  const cancel=button('取消',()=>dialog.close());
  form.append(el('div',{class:'form-submit-row'},cancel,save));
  const first=form.querySelector('input:not([type=checkbox]):not([type=file]),textarea,select');if(first)first.autofocus=true;
  dialog=modal(title,form,{wide:options.wide});
  form.addEventListener('submit',async event=>{
    event.preventDefault();error.textContent='';
    await busy(save,async()=>{try{await onSubmit(new FormData(form),form);dialog.close();}catch(err){error.textContent=err.message||'保存失败。';}});
  });
  return {dialog,form,grid,error};
}
function field(name,label,options={}) {
  const id=`field-${++modalSequence}-${name}`;
  let control;
  if(options.options)control=el('select',{name,id,required:options.required,disabled:options.disabled},...options.options.map(o=>{const[value,text]=Array.isArray(o)?o:[o,labels[o]||o];return el('option',{value,selected:String(value)===String(options.value??'')},text);}));
  else if(options.textarea)control=el('textarea',{name,id,required:options.required,disabled:options.disabled,rows:options.rows||3,class:options.json?'json':'',placeholder:options.placeholder||'',value:options.value??'',maxlength:options.maxlength||100000});
  else control=el('input',{name,id,type:options.type||'text',required:options.required,disabled:options.disabled,value:options.value??'',placeholder:options.placeholder||'',min:options.min,max:options.max,step:options.step,maxlength:options.maxlength||500});
  const hintId=`${id}-hint`;if(options.hint)control.setAttribute('aria-describedby',hintId);
  return el('div',{class:`field${options.full?' full':''}`},el('label',{for:id},label,options.required?el('span',{class:'required','aria-hidden':'true'},' *'):null),options.hint?el('p',{class:'field-hint',id:hintId},options.hint):null,control);
}
function evidencePicker(selected=[],observationOnly=false) {
  const list=(state.workspace?.evidence||[]).filter(e=>!observationOnly||['observation','trace'].includes(e.kind));
  const group=el('fieldset',{class:'field full evidence-fieldset'},el('legend',{class:'field-label'},'引用证据'));
  if(!list.length){group.append(el('p',{class:'field-hint'},'当前没有可引用的证据。可以先保存为“未知”，再补充资料。'));return group;}
  group.append(el('div',{class:'checkbox-list'},...list.map(e=>{const id=`evidence-option-${++modalSequence}`;return el('label',{class:'checkbox-option',for:id},el('input',{type:'checkbox',id,name:'evidence_ids',value:e.id,checked:selected.includes(e.id)}),el('span',{},e.title),badge(e.kind));})));
  return group;
}
function parseJSON(value,label='JSON',fallback={}){if(!String(value||'').trim())return fallback;try{return JSON.parse(value);}catch(error){throw new Error(`${label} 格式不正确：${error.message}`);}}
function lines(value){return String(value||'').split('\n').map(s=>s.trim()).filter(Boolean);}

function projectDialog(project=null) {
  const p=project||{};
  const targetLocked=Boolean(project&&state.workspace&&['evidence','mechanisms','hypotheses','experiments'].some(key=>state.workspace[key]?.length));
  formDialog(project?'编辑研究':'新建研究',[
    targetLocked?el('div',{class:'field full'},notice('此研究已有关联记录，游戏、平台和目标版本已固定。研究其他版本时请新建研究，以保留原始证据的适用范围。','neutral')):null,
    field('name','研究名称',{required:true,value:p.name,placeholder:'例如：合成玩法的边界规则',full:true,maxlength:200}),
    field('game','游戏 / 样本名称',{required:true,value:p.game,disabled:targetLocked,placeholder:'游戏名或原创实验样本'}),
    field('platform','平台',{options:['web','android','unity','godot','desktop','other'],disabled:targetLocked,value:p.platform||'web'}),
    field('version','目标版本',{value:p.version,disabled:targetLocked,placeholder:'版本号、提交号或观察日期'}),
    field('question','研究问题',{required:true,textarea:true,full:true,value:p.question,placeholder:'这次研究需要回答什么？什么观察能够改变判断？',maxlength:5000}),
    field('notes','补充说明',{textarea:true,full:true,value:p.notes,placeholder:'可用材料、研究范围与已知限制',maxlength:10000}),
  ],async data=>{
    const payload=Object.fromEntries(data.entries());
    const saved=await api(project?`/api/projects/${encodeURIComponent(project.id)}`:'/api/projects',{method:project?'PATCH':'POST',body:payload});
    state.suggestions=[];if(!project){state.view='overview';history.replaceState(null,'','#overview');}await loadProjects(saved.id||project?.id);toast(project?'研究设置已保存。':'研究已创建，可以开始添加资料。');
  },{submit:project?'保存修改':'创建研究'});
}

function evidenceDialog(kind='note') {
  formDialog('添加证据记录',[
    field('title','记录标题',{required:true,full:true,placeholder:'简明描述这份证据',maxlength:300}),
    field('kind','记录类型',{options:['note','source','observation','trace'],value:kind}),
    field('locator','具体位置',{placeholder:'文件行号、录屏时间或场景编号'}),
    field('source_uri','来源地址',{full:true,placeholder:'可选：原始网页、文件名称或采集位置'}),
    field('content','内容',{textarea:true,full:true,required:true,rows:8,placeholder:kind==='observation'?'例如：{"after":"open","scenario":"第一次点击"}':'粘贴原文或记录实际观察。证据保存后不可原位修改。',hint:kind==='observation'?'结构化观察可保存为 JSON，便于在实验中用字段路径核对实际值。':'内容将计算哈希；更正时新增记录，并说明与旧记录的关系。'}),
  ],async data=>{await api(projectPath('/evidence'),{method:'POST',body:{...Object.fromEntries(data.entries()),metadata:{}}});await refreshWorkspace();toast('证据记录已保存。');},{submit:'保存证据'});
}

function importDialog() {
  const file=el('input',{type:'file',name:'file',id:'import-file',class:'upload-file',required:true,'aria-describedby':'import-file-hint'});
  const zone=el('div',{class:'upload-zone'},icon('upload',25),el('label',{for:'import-file',class:'field-label'},'选择要导入的文件'),el('p',{id:'import-file-hint'},'源码、文本、JSON、CSV、图片、录屏或 ZIP · 单个文件不超过 8 MiB'),file);
  formDialog('导入研究资料',[
    zone,field('kind','资料类型',{full:true,options:[['','自动识别'],['source','原始文本 / 源码'],['observation','实际观察日志'],['trace','工具操作轨迹'],['artifact','文件与资源材料']],hint:'从原创样例下载的实际操作记录可选择“实际观察日志”，供后续对照实验引用。'}),field('source_uri','来源地址',{full:true,placeholder:'可选：原始仓库、网页或采集位置'}),field('locator','具体位置',{full:true,placeholder:'例如：版本 1.2 / 第 3 场 / 00:18–00:24'}),
  ],async(data,form)=>{
    const selected=form.querySelector('input[type=file]').files[0];if(!selected)throw new Error('请选择一个文件。');if(selected.size>8*1024*1024)throw new Error('文件超过 8 MiB。请拆分材料后重新导入。');
    const encoded=await new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).split(',')[1]);reader.onerror=()=>reject(new Error('无法读取这个文件。'));reader.readAsDataURL(selected);});
    const payload={name:selected.name,content_base64:encoded,source_uri:String(data.get('source_uri')||''),locator:String(data.get('locator')||'')};if(data.get('kind'))payload.kind=String(data.get('kind'));
    await api(projectPath('/import'),{method:'POST',body:payload});await refreshWorkspace();toast(`已导入 ${selected.name}，原始文件与内容哈希已保存。`);
  },{submit:'导入并检查'});
}

function evidenceDetail(e) {
  const details=el('dl',{class:'data-list'},el('dt',{},'记录类型'),el('dd',{},badge(e.kind)),el('dt',{},'来源'),el('dd',{},e.source_uri||'未注明'),el('dt',{},'定位'),el('dd',{},e.locator||'未注明'),el('dt',{},'添加时间'),el('dd',{},date(e.created_at)),el('dt',{},'内容哈希'),el('dd',{class:'mono'},e.sha256||'未记录'));
  if(e.artifact_sha256)details.append(el('dt',{},'原文件哈希'),el('dd',{class:'mono'},e.artifact_sha256));
  const content=el('div',{},details);
  if(e.artifact_path){
    const artifactUrl=`/api/evidence/${encodeURIComponent(e.id)}/artifact`;
    const fileName=e.metadata?.file_name||e.metadata?.filename||e.title||'artifact';
    content.append(el('div',{class:'artifact-actions'},el('a',{class:'button',href:artifactUrl,download:fileName},icon('download',15),'下载原始文件'),el('span',{class:'subtle'},e.artifact_size!==undefined?`${Number(e.artifact_size).toLocaleString('zh-CN')} 字节 · 哈希核验后提供`:'')));
    const hint=[e.metadata?.media_type,e.metadata?.mime_type,e.metadata?.format,fileName].filter(Boolean).join(' ').toLowerCase();
    if(/image\/(png|jpeg|webp)|\b(png|jpe?g|webp)\b/.test(hint)){
      const figure=el('figure',{class:'artifact-preview'},el('figcaption',{},'原始图像'));
      const preview=el('img',{src:`${artifactUrl}?preview=1`,alt:`证据原图：${e.title||'图像记录'}`,loading:'lazy'});
      preview.addEventListener('error',()=>figure.replaceChildren(el('p',{class:'info-note'},'图像预览不可用。请下载原始文件检查，或核验文件完整性。')));
      figure.append(preview);content.append(figure);
    }
  }
  content.append(el('h2',{class:'evidence-content-title'},'保存的内容'),el('pre',{class:'content-block'},e.content||'无文本内容。'));
  if(e.metadata&&Object.keys(e.metadata).length)content.append(el('details',{class:'form-section'},el('summary',{},'元数据'),el('pre',{class:'content-block code'},textOf(e.metadata))));
  modal(e.title||'证据记录',content,{wide:true});
}

function mechanismDialog(existing=null,suggestion=null,suggestionIndex=-1) {
  const m=existing||suggestion||{};
  const fields=[
    field('name','机制名称',{required:true,full:true,value:m.name,placeholder:'例如：同一方块每步只能合并一次',maxlength:200}),
    field('category','分类',{value:m.category||'核心规则',options:['核心规则','状态与交互','成长与解锁','数值与经济','内容与关卡','社交与匹配','美术与资产','技术实现','其他'].concat(m.category&&!['核心规则','状态与交互','成长与解锁','数值与经济','内容与关卡','社交与匹配','美术与资产','技术实现','其他'].includes(m.category)?[m.category]:[])}),
    field('evidence_status','依据类型',{value:m.evidence_status||'unknown',options:['unknown','observed','recovered','inferred'],hint:'有资料不代表已验证；选择与来源相符的类型。'}),
    field('description','机制描述',{required:true,textarea:true,full:true,value:m.description,rows:4,placeholder:'输入、条件、状态变化、反馈，以及当前适用范围。'}),
    evidencePicker(m.evidence_ids||[]),
    el('details',{class:'form-section'},el('summary',{},'结构化规则（可选）'),field('rules','规则 JSON',{textarea:true,json:true,full:true,value:JSON.stringify(m.rules||{},null,2),hint:'仅保存数据定义，不执行代码。'})),
  ];
  if(existing)fields.unshift(el('div',{class:'field full'},notice(`当前验证状态：${labels[m.validation_status]||'待验证'}。验证状态由实验更新，编辑描述不会自动获得支持。`,'neutral')));
  formDialog(existing?'编辑机制':suggestion?'检查候选机制':'添加机制',fields,async data=>{
    const evidenceIds=data.getAll('evidence_ids');const status=String(data.get('evidence_status'));
    if(status!=='unknown'&&!evidenceIds.length)throw new Error('请选择至少一条证据，或把依据类型设为“未知”。');
    const rules=parseJSON(data.get('rules'),'规则 JSON');if(!rules||Array.isArray(rules)||typeof rules!=='object')throw new Error('规则 JSON 必须是一个对象。');
    const payload={name:String(data.get('name')),category:String(data.get('category')),description:String(data.get('description')),evidence_status:status,evidence_ids:evidenceIds,rules};
    await api(existing?`/api/mechanisms/${encodeURIComponent(existing.id)}`:projectPath('/mechanisms'),{method:existing?'PATCH':'POST',body:payload});
    if(suggestionIndex>=0)state.suggestions.splice(suggestionIndex,1);
    await refreshWorkspace();toast(existing?'机制已更新。':'机制已保存，验证状态仍由实验决定。');
  },{submit:existing?'保存修改':suggestion?'采纳为机制记录':'保存机制',wide:true});
}

function hypothesisDialog(mechanismId='') {
  const mechanisms=state.workspace.mechanisms||[];
  if(!mechanisms.length){toast('请先添加一个机制，再为它提出假设。',true);return;}
  formDialog('建立竞争性假设',[
    field('mechanism_id','关联机制',{required:true,full:true,options:mechanisms.map(m=>[m.id,m.name]),value:mechanismId||mechanisms[0].id}),
    field('statement','待检验的解释',{required:true,textarea:true,full:true,rows:3,placeholder:'例如：连续失败会触发难度调整。'}),
    field('alternatives','替代解释',{textarea:true,full:true,rows:3,placeholder:'每行一条，例如：\n关卡序列本身不同\n随机波动\n玩家策略改变'}),
    evidencePicker([]),
    field('predictions','可区分解释的预测（JSON）',{textarea:true,json:true,full:true,value:'[\n  {"probe":"操作 A 后执行 B", "input":["A","B"], "expected":"预期状态", "cost":1}\n]',hint:'对多个假设使用相同 probe 与 input、不同 expected，系统会优先建议能够区分解释的观察。cost 是你声明的相对观察成本。'}),
  ],async data=>{
    const predictions=parseJSON(data.get('predictions'),'预测 JSON',[]);if(!Array.isArray(predictions)||predictions.some(p=>!p||Array.isArray(p)||typeof p!=='object'))throw new Error('预测必须是 JSON 对象数组。');
    await api(projectPath('/hypotheses'),{method:'POST',body:{mechanism_id:String(data.get('mechanism_id')),statement:String(data.get('statement')),alternatives:lines(data.get('alternatives')),predictions,evidence_ids:data.getAll('evidence_ids')}});state.mechanismTab='hypotheses';await refreshWorkspace();toast('假设已保存，可以据此设计验证实验。');
  },{submit:'保存假设',wide:true});
}

const experimentTemplates={
  transition:{initial_state:'idle',transitions:[{from:'idle',event:'start',to:'playing'},{from:'playing',event:'finish',to:'done'}],events:['start','finish'],expected_states:['idle','playing','done']},
  probability:{outcomes:[{name:'普通',weight:9,value:2},{name:'稀有',weight:1,value:4}],trials:1000,seed:42,event:'稀有',expected_probability:0.1},
  economy:{starting_balance:100,income_per_step:10,spend_per_step:12,steps:30,runs:100,seed:42,income_probability:1,floor_at_zero:true},
  observation:{checks:[{name:'状态对照',expected:'open',actual:'open',evidence_id:'',actual_path:'/after'}]},
};
function experimentDialog(plan=null,mechanismId='',hypothesisId='') {
  const mechanisms=state.workspace.mechanisms||[],hypotheses=state.workspace.hypotheses||[];
  const plannedKind=['transition','probability','economy','observation'].includes(plan?.kind)?plan.kind:plan?'observation':'transition';
  const experimentSpec=plan?.spec||structuredClone(experimentTemplates[plannedKind]);
  const intro=el('div',{class:'field full'},notice('选择模板并修改为你的实验。模板中的数值只是起始参数，不代表目标游戏的真实规则。','neutral'));
  const helper=el('div',{class:'form-display'},'按给定事件重放状态转换，核对结果是否符合预期。');
  const parameterFields=el('div',{class:'form-grid experiment-parameters'});
  const advanced=el('details',{class:'form-section'},el('summary',{},'高级：查看或直接编辑实验 JSON'),
    field('spec','完整实验定义',{textarea:true,json:true,required:true,full:true,rows:13,value:JSON.stringify(experimentSpec,null,2),hint:'基础参数会同步到这里；也可以直接编辑复杂规则或多个观察检查。修改基础参数会重新生成定义。'}));
  const create=formDialog('新建验证实验',[
    intro,field('name','实验名称',{required:true,full:true,value:plan?.name||plan?.title||'',placeholder:'例如：一次移动是否允许连续合并',maxlength:250}),
    field('kind','实验类型',{options:[['transition','状态转换重放'],['probability','概率仿真'],['economy','经济仿真'],['observation','实际观察对照']],value:plannedKind}),
    field('mechanism_id','关联机制',{options:[['','独立实验'],...mechanisms.map(m=>[m.id,m.name])],value:mechanismId||''}),
    field('hypothesis_id','关联假设',{full:true,options:[['','仅验证机制（不关联假设）'],...hypotheses.map(h=>[h.id,h.statement])],value:hypothesisId||'',hint:'关联假设时，实际观察实验只更新该假设。选择“仅验证机制”时，直接更新所选机制的验证状态。仿真不会提升观察支持。'}),
    el('div',{class:'field full'},helper),
    el('div',{class:'field full'},parameterFields),advanced,
  ],async data=>{
    const spec=parseJSON(data.get('spec'),'实验定义');if(!spec||typeof spec!=='object'||Array.isArray(spec))throw new Error('实验定义必须是一个 JSON 对象。');
    const payload={name:String(data.get('name')),kind:String(data.get('kind')),mechanism_id:String(data.get('mechanism_id'))||null,hypothesis_id:String(data.get('hypothesis_id'))||null,spec};
    await api(projectPath('/experiments'),{method:'POST',body:payload});state.view='experiments';history.replaceState(null,'','#experiments');await refreshWorkspace();toast('实验已创建。点击“运行实验”执行并保存回执。');
  },{submit:'创建实验',wide:true});
  const kindSelect=create.form.elements.namedItem('kind'),specInput=create.form.elements.namedItem('spec');
  const hints={transition:'按给定事件重放状态转换，核对结果是否符合预期。',probability:'使用固定随机种子抽样，比较理论概率与模拟频率。仿真不能证明真实游戏概率。',economy:'按声明的产出、消耗与概率模拟余额轨迹。它不预测真实玩家行为。',observation:'引用观察 / 轨迹证据。actual 必须与证据 JSON 中 actual_path 指向的值一致；没有路径时与完整内容对照。'};
  function updateHelper(kind){helper.replaceChildren(document.createTextNode(hints[kind]));if(kind==='observation'){
    const observations=state.workspace.evidence.filter(e=>['observation','trace'].includes(e.kind));
    helper.append(el('div',{class:'spacer'}));
    if(observations.length)helper.append(el('span',{},'可引用记录：'),el('div',{class:'evidence-refs'},...observations.map(e=>el('button',{class:'evidence-ref',type:'button',onClick:()=>{create.form.elements.namedItem('param_evidence').value=e.id;syncParameters();}},e.title,' · ',shortId(e.id)))));
    else helper.append(el('p',{},'当前没有观察证据。请先在“证据资料”中添加一次实际观察。'));
  }}
  function renderParameters(kind,spec){
    const numberField=(name,label,value,opts={})=>field(`param_${name}`,label,{type:'number',value,min:0,step:'any',...opts});
    if(kind==='transition')parameterFields.replaceChildren(
      field('param_initial','初始状态',{value:spec.initial_state||'idle'}),
      field('param_events','操作顺序',{value:(spec.events||[]).join(', '),hint:'事件之间用英文逗号分隔。'}),
      field('param_transitions','转换规则',{textarea:true,full:true,rows:4,value:(spec.transitions||[]).map(x=>`${x.from}, ${x.event}, ${x.to}`).join('\n'),hint:'每行写一个转换：起始状态, 触发事件, 目标状态。'}),
      field('param_expected_states','预期状态序列',{full:true,value:(spec.expected_states||[]).join(', '),hint:'包括初始状态，使用英文逗号分隔。'}));
    else if(kind==='probability')parameterFields.replaceChildren(
      field('param_outcomes','结果与权重',{textarea:true,full:true,rows:3,value:(spec.outcomes||[]).map(o=>`${o.name}, ${o.weight}, ${o.value??0}`).join('\n'),hint:'每行：结果名称, 相对权重, 数值。权重会自动归一化。'}),
      field('param_event','要检查的结果',{value:spec.event||''}),
      numberField('probability','预期概率',spec.expected_probability??0.1,{max:1,step:0.01}),
      numberField('trials','抽样次数',spec.trials||1000,{min:1,max:100000,step:1}),
      numberField('seed','随机种子',spec.seed??42,{step:1}));
    else if(kind==='economy')parameterFields.replaceChildren(
      numberField('starting_balance','初始余额',spec.starting_balance??100),
      numberField('income_per_step','每步收入',spec.income_per_step??10),
      numberField('spend_per_step','每步消耗',spec.spend_per_step??12),
      numberField('income_probability','获得收入的概率',spec.income_probability??1,{max:1,step:0.01}),
      numberField('steps','模拟步数',spec.steps??30,{min:1,step:1}),
      numberField('runs','模拟次数',spec.runs??100,{min:1,step:1}),
      numberField('seed','随机种子',spec.seed??42,{step:1}),
      field('param_floor','余额下限',{options:[['true','最低为 0'],['false','允许负余额']],value:String(spec.floor_at_zero!==false)}));
    else {
      const check=spec.checks?.[0]||{};
      const records=state.workspace.evidence.filter(e=>['observation','trace'].includes(e.kind));
      parameterFields.replaceChildren(
        field('param_evidence','实际观察记录',{full:true,options:[['','选择一条观察证据'],...records.map(e=>[e.id,e.title])],value:check.evidence_id||''}),
        field('param_check_name','检查项名称',{value:check.name||'状态对照'}),
        field('param_path','结果字段路径',{value:check.actual_path||'',placeholder:'例如 /after 或 /state',hint:'JSON Pointer；留空时核对完整内容。'}),
        field('param_expected','预期结果',{textarea:true,value:textOf(check.expected??'open'),rows:2,hint:'填写事先预期的值。支持文本、数字或 JSON。'}),
        field('param_actual','证据中的实际结果',{textarea:true,value:textOf(check.actual??''),rows:2,hint:'从所选记录与字段路径读取，不可手工改写。'}));
      const actual=create.form.elements.namedItem('param_actual');if(actual)actual.readOnly=true;
    }
  }
  const param=name=>create.form.elements.namedItem(`param_${name}`)?.value||'';
  const scalar=value=>{try{return JSON.parse(value);}catch(_){return value;}};
  function syncParameters(){
    const kind=kindSelect.value;let spec;
    if(kind==='transition')spec={initial_state:param('initial'),transitions:lines(param('transitions')).map(row=>{const p=row.split(',').map(x=>x.trim());return {from:p[0]||'',event:p[1]||'',to:p[2]||''};}),events:param('events').split(',').map(x=>x.trim()).filter(Boolean),expected_states:param('expected_states').split(',').map(x=>x.trim()).filter(Boolean)};
    else if(kind==='probability')spec={outcomes:lines(param('outcomes')).map(row=>{const p=row.split(',').map(x=>x.trim());return {name:p[0]||'',weight:Number(p[1]),value:Number(p[2]||0)};}),trials:Number(param('trials')),seed:Number(param('seed')),event:param('event'),expected_probability:Number(param('probability'))};
    else if(kind==='economy')spec={starting_balance:Number(param('starting_balance')),income_per_step:Number(param('income_per_step')),spend_per_step:Number(param('spend_per_step')),income_probability:Number(param('income_probability')),steps:Number(param('steps')),runs:Number(param('runs')),seed:Number(param('seed')),floor_at_zero:param('floor')==='true'};
    else {
      const record=state.workspace.evidence.find(e=>e.id===param('evidence'));
      let actual=record?scalar(record.content):'';const pointer=param('path');
      if(record&&pointer){try{if(!pointer.startsWith('/'))throw new Error();for(const part of pointer.slice(1).split('/')){const key=part.replace(/~1/g,'/').replace(/~0/g,'~');if(actual===null||typeof actual!=='object'||!Object.hasOwn(actual,key))throw new Error();actual=actual[key];}}catch(_){actual=null;}}
      create.form.elements.namedItem('param_actual').value=textOf(actual);
      const check={name:param('check_name'),expected:scalar(param('expected')),actual,evidence_id:param('evidence')};if(pointer)check.actual_path=pointer;
      spec={checks:[check]};
    }
    specInput.value=JSON.stringify(spec,null,2);
  }
  parameterFields.addEventListener('input',syncParameters);parameterFields.addEventListener('change',syncParameters);
  kindSelect.addEventListener('change',()=>{const kind=kindSelect.value;specInput.value=JSON.stringify(experimentTemplates[kind],null,2);renderParameters(kind,experimentTemplates[kind]);updateHelper(kind);});
  renderParameters(plannedKind,experimentSpec);updateHelper(plannedKind);
  const mech=create.form.elements.namedItem('mechanism_id');const hyp=create.form.elements.namedItem('hypothesis_id');
  hyp.addEventListener('change',()=>{const found=hypotheses.find(h=>h.id===hyp.value);if(found)mech.value=found.mechanism_id;});
  mech.addEventListener('change',()=>{const found=hypotheses.find(h=>h.id===hyp.value);if(found&&found.mechanism_id!==mech.value)hyp.value='';});
}
function experimentDetail(e) {
  const content=el('div',{},el('div',{class:'inline-wrap'},badge(e.kind),badge(e.status)),el('h2',{class:'evidence-content-title'},'实验定义'),el('pre',{class:'content-block code'},textOf(e.spec)));
  if(e.result&&Object.keys(e.result).length)content.append(el('h2',{class:'evidence-content-title'},'执行结果'),el('pre',{class:'content-block code'},textOf(e.result)));
  modal(e.name||'实验详情',content,{wide:true});
}

function jsonDialog(title,value){modal(title,el('pre',{class:'content-block code'},textOf(value)),{wide:true});}
async function checkIntegrity(event){await busy(event?.currentTarget,async()=>{const result=await api(projectPath('/integrity'));modal('证据完整性检查',el('div',{class:'integrity-result'},el('p',{},'检查当前项目保存的内容、原始文件哈希与记录关系。'),el('pre',{},textOf(result))),{wide:true});});}

function adapterDialog(adapter) {
  if(!adapter.available){modal(`${adapter.name||adapter.id} · 配置要求`,el('div',{},notice(adapter.reason||'当前环境缺少依赖。'),el('p',{class:'info-note'},'请按项目文档在运行服务的同一 Python 环境安装工具，然后刷新状态。浏览器不会自动安装软件或修改本机配置。'),el('div',{class:'spacer'}),el('a',{class:'button',href:'https://github.com/siskosun/Game-Intelligence/blob/main/docs/INTEGRATIONS.md',target:'_blank',rel:'noopener noreferrer'},'查看接入文档',icon('external',14))));return;}
  if(!state.projectId){toast('请先选择或创建一个研究，用来保存工具执行记录。',true);return;}
  const payload=adapterTemplate(adapter.id);
  const basicInputs=el('div',{class:'adapter-inputs'});
  const artifactTool=['static','unitypy','rea','video'].includes(adapter.id);
  if(artifactTool){
    const files=state.workspace.evidence.filter(e=>e.artifact_path);
    basicInputs.append(field('input_evidence','输入文件',{options:[['','选择已导入的原始文件'],...files.map(e=>[e.id,e.title])],value:payload.evidence_id,hint:files.length?'选择文件会更新下面的 evidence_id。需要更换文件时，先在证据资料中导入。':'当前没有原始文件，请先在证据资料中导入后再运行。'}));
    if(adapter.id==='video')basicInputs.append(field('input_interval','采样间隔（秒）',{type:'number',min:0.1,max:600,step:0.1,value:payload.interval_seconds}),field('input_frames','最多采样帧数',{type:'number',min:1,max:20,step:1,value:payload.max_frames,hint:'提取时间戳与原始画面，画面含义需要进一步核对。'}));
  }else if(adapter.id==='playwright'){
    basicInputs.append(field('input_url','目标页面地址',{type:'url',value:payload.url,hint:'默认提供原创样例。请修改为你授权操作的本地页面；动作在下方 JSON 中定义。'}));
  }
  const formState=formDialog(`运行 ${adapter.name||adapter.id}`,[
    el('div',{class:'field full'},notice('只操作你明确提供的目标。执行结果会作为证据保存；失败与缺少依赖也会保留回执。','neutral')),
    basicInputs.childElementCount?basicInputs:null,
    field('payload','工具输入（JSON）',{textarea:true,json:true,required:true,full:true,rows:15,value:JSON.stringify(payload,null,2),hint:/playwright|browser/.test(adapter.id)?'默认仅允许本地网页。动作按顺序执行并记录。':'具体支持字段见接入文档；网页端不接受任意宿主文件路径或 shell 命令。'}),
  ],async data=>{
    const input=parseJSON(data.get('payload'),'工具输入');if(!input||typeof input!=='object'||Array.isArray(input))throw new Error('工具输入必须是一个对象。');
    try{const result=await api(projectPath(`/adapters/${encodeURIComponent(adapter.id)}/run`),{method:'POST',body:input,timeout:180000});
    await refreshWorkspace();const status=result.run?.status||'succeeded';toast(status==='succeeded'?'工具执行已完成，回执与证据已保存。':`工具${status==='blocked'?'未执行':'执行失败'}：${result.run?.error?.message||'请查看执行回执。'}`,status!=='succeeded');}catch(error){await refreshWorkspace();throw error;}
  },{submit:'运行并保存回执',wide:true});
  const syncInput=()=>{
    const form=formState.form;
    let input;try{input=JSON.parse(form.elements.namedItem('payload').value);}catch(_){formState.error.textContent='工具 JSON 格式不正确。请先修正，再修改基础输入。';return;}
    if(!input||Array.isArray(input)||typeof input!=='object'){formState.error.textContent='工具输入必须是一个 JSON 对象。';return;}
    if(artifactTool)input.evidence_id=form.elements.namedItem('input_evidence').value;
    if(adapter.id==='video'){input.interval_seconds=Number(form.elements.namedItem('input_interval').value);input.max_frames=Number(form.elements.namedItem('input_frames').value);}
    if(adapter.id==='playwright')input.url=form.elements.namedItem('input_url').value;
    form.elements.namedItem('payload').value=JSON.stringify(input,null,2);formState.error.textContent='';
  };
  basicInputs.addEventListener('input',syncInput);basicInputs.addEventListener('change',syncInput);
}
function adapterTemplate(id){
  if(/playwright|browser/.test(id))return {url:`${location.origin}/fixture/index.html`,actions:[{type:'observe',selector:'#state-json'},{type:'click',selector:'#charge'},{type:'click',selector:'#activate'},{type:'observe',selector:'#state-json'},{type:'screenshot'}]};
  if(/airtest/.test(id))return {device_uri:'Android:///DEVICE_SERIAL',actions:[{type:'screenshot'}]};
  if(id==='video')return {evidence_id:state.workspace?.evidence.find(e=>e.artifact_path)?.id||'选择已导入的录屏证据 ID',interval_seconds:2,max_frames:8};
  if(/unity|static|rea/.test(id))return {evidence_id:state.workspace?.evidence.find(e=>e.artifact_path)?.id||'选择已导入的资源证据 ID'};
  return {};
}

async function init(){
  state.view=Object.hasOwn(views,location.hash.slice(1))?location.hash.slice(1):'overview';
  $('#new-project').addEventListener('click',()=>projectDialog());
  $('#project-select').addEventListener('change',event=>selectProject(event.target.value).catch(error=>toast(error.message,true)));
  const menu=$('#menu-toggle');menu.addEventListener('click',()=>{const open=$('#sidebar').classList.toggle('is-open');menu.setAttribute('aria-expanded',String(open));menu.setAttribute('aria-label',open?'收起导航':'展开导航');});
  $('#sidebar-close').addEventListener('click',()=>{$('#sidebar').classList.remove('is-open');menu.setAttribute('aria-expanded','false');menu.setAttribute('aria-label','展开导航');menu.focus();});
  $('#sidebar').addEventListener('click',event=>{if(event.target.closest('a[href^="#"]')){$('#sidebar').classList.remove('is-open');menu.setAttribute('aria-expanded','false');menu.setAttribute('aria-label','展开导航');main.focus({preventScroll:true});}});
  window.addEventListener('hashchange',()=>{const view=location.hash.slice(1);if(view==='main')return;state.view=Object.hasOwn(views,view)?view:'overview';renderView().catch(error=>toast(error.message,true));});
  try{await api('/api/health',{timeout:15000});$('#connection-status').className='connection ready';$('#connection-status').replaceChildren(el('span',{class:'connection-dot'}),'本地服务已连接');await loadProjects();}
  catch(error){$('#connection-status').className='connection failed';$('#connection-status').replaceChildren(el('span',{class:'connection-dot'}),'连接不可用');refreshNavigation();main.replaceChildren(heading(),errorCard(error,()=>location.reload()));}
}
init();
