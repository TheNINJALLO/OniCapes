'use strict';
let state={revision:0,capes:[]}, session=null, tab='catalogue', pageIndex=0;
const PAGE_SIZE=24;
const $=id=>document.getElementById(id);
const el=(tag,content,cls)=>{const n=document.createElement(tag);if(content!==undefined)n.textContent=content;if(cls)n.className=cls;return n;};
const notify=(message,bad=false)=>{$('status').textContent=message;$('status').className=bad?'error':'success';};
function preview(base){const cv=el('canvas',undefined,'faces');cv.width=22;cv.height=16;const im=new Image();im.onload=()=>{const c=cv.getContext('2d');c.imageSmoothingEnabled=false;c.drawImage(im,1,1,10,16,0,0,10,16);c.drawImage(im,12,1,10,16,12,0,10,16);};im.src='data:image/png;base64,'+base;cv.setAttribute('aria-label','Two broad cape texture faces');return cv;}
async function request(path,data){
 const response=await fetch(path,{method:data!==undefined?'POST':'GET',credentials:'same-origin',headers:{...(session&&data!==undefined?{'X-CSRF-Token':session.csrf}:{}),...(data!==undefined?{'Content-Type':'application/json'}:{})},body:data!==undefined?JSON.stringify(data):undefined,cache:'no-store'});
 const out=await response.json();if(!response.ok){const error=new Error(out.error||'Request failed');error.status=response.status;throw error;}return out;
}
async function refresh(){try{state=await request(session?'/api/admin/state':'/api/public');render();notify(`${state.capes.length} catalogue entries loaded.`);}catch(e){notify(e.message,true);throw e;}}
async function act(op,data,revision=state.revision){try{const out=await request('/api/admin/action',{op,data,revision});await refresh();notify('Saved: '+op+(out.result?.id?' | '+out.result.id:out.result?.submission?' | '+out.result.submission:''));return out;}catch(e){if(e.status===409){$('editDialog').close();try{await refresh();}catch{}notify('The catalogue changed. Review the refreshed data before trying again.',true);}else notify(e.message,true);throw e;}}
function option(select,value,label){const o=el('option',label);o.value=value;select.append(o);}
function button(label,fn,cls){const b=el('button',label,cls);b.type='button';b.addEventListener('click',()=>Promise.resolve(fn()).catch(e=>notify(e.message,true)));return b;}
function field(parent,label,value,kind='input'){const wrap=el('label',label);const f=el(kind);f.setAttribute('aria-label',label);f.value=value;wrap.append(f);parent.append(wrap);return f;}
function check(parent,label,value){const w=el('label',undefined,'check'), f=el('input');f.type='checkbox';f.checked=!!value;w.append(f,document.createTextNode(label));parent.append(w);return f;}
function setTab(name){tab=name;for(const b of $('tabs').querySelectorAll('button')){b.hidden=b.dataset.tab!=='catalogue'&&!session;b.setAttribute('aria-pressed',String(b.dataset.tab===tab));}for(const id of ['catalogue','access','review','publishing','staff','audit'])$(id).hidden=id!==tab;}
function render(){const old=$('category').value;$('category').replaceChildren();option($('category'),'','All categories');for(const c of [...new Set(state.capes.map(c=>c.category))].sort())option($('category'),c,c);$('category').value=old;$('loginButton').hidden=!!session;$('logout').hidden=!session;$('passwordButton').hidden=!session;setTab(session?tab:'catalogue');renderCards();if(!session)return;
$('knownPlayers').replaceChildren();for(const [id,p] of Object.entries(state.players))option($('knownPlayers'),p.name,p.name+' | '+id);
for(const [id,items] of [['capeTarget',state.capes.map(c=>[c.id,c.name+' ('+c.id+')'])],['groupTarget',Object.entries(state.groups).map(([id,g])=>[id,g.name])]]){const old=$(id).value;$(id).replaceChildren();for(const [value,name] of items)option($(id),value,name);if([...$(id).options].some(o=>o.value===old))$(id).value=old;}
$('awards').hidden=!state.tracks;
$('rewardTrack').replaceChildren();
for(const [id,label] of Object.entries(state.tracks||{})) option($('rewardTrack'),id,label);
playerDetails();renderSubmissions();renderPublication(state.publication||{});$('auditRows').replaceChildren();for(const a of [...state.audit].reverse()){const row=el('div',undefined,'auditrow');row.append(el('small',a.at+' | '+a.actor),el('div',a.action+' | '+a.detail));$('auditRows').append(row);}}
function accessLabel(c){return c.base_access?'base':c.access;}
function renderCards(){const q=$('search').value.toLowerCase().trim(),cat=$('category').value,access=$('accessFilter').value;const capes=state.capes.filter(c=>(!q||[c.name,c.id,c.category,c.description,c.author].join(' ').toLowerCase().includes(q))&&(!cat||c.category===cat)&&(!access||accessLabel(c)===access));$('cards').replaceChildren();$('count').textContent=`${capes.length} matching / ${state.capes.length} total. Base capes are included by default. Restricted capes need staff access.`;
pageIndex=Math.min(pageIndex,Math.max(0,Math.ceil(capes.length/PAGE_SIZE)-1));$('previousPage').disabled=pageIndex===0;$('nextPage').disabled=(pageIndex+1)*PAGE_SIZE>=capes.length;$('pageLabel').textContent='Page '+(pageIndex+1)+' of '+Math.max(1,Math.ceil(capes.length/PAGE_SIZE));for(const c of capes.slice(pageIndex*PAGE_SIZE,(pageIndex+1)*PAGE_SIZE)){const card=el('article',undefined,'card');card.append(preview(c.png_base64),el('span',accessLabel(c),'badge'));if(!c.enabled)card.append(el('span','disabled','badge'));if(!c.visible)card.append(el('span','hidden','badge'));card.append(el('h2',c.name),el('small',c.category),el('p',c.description),el('code',c.id));if(c.author)card.append(el('p','Credit: '+c.author));if(session){const controls=el('div',undefined,'toolbar');controls.append(button('Edit catalogue entry',()=>editCape(c)));card.append(controls);}$('cards').append(card);}}
function editCape(c){const d=$('editBody'),revision=state.revision;d.replaceChildren(el('h2','Edit: '+c.name),preview(c.png_base64));const name=field(d,'Name',c.name),desc=field(d,'Description',c.description,'textarea'),category=field(d,'Category',c.category),author=field(d,'Creator credit',c.author),access=field(d,'Access','','select');option(access,'public','Public');option(access,'restricted','Restricted');access.value=c.access;const enabled=check(d,'Enabled',c.enabled),visible=check(d,'Visible in the full/public catalogue',c.visible);const permission=field(d,'Optional permission node (an alternate unlock route)',c.permission||'');const groups=el('div',undefined,'groupchecks');d.append(el('p','Allowed groups (Base Capes includes players by default)'),groups);const boxes={};for(const [gid,g] of Object.entries(state.groups)){if(gid==='base_capes'&&!c.bundled_base)continue;boxes[gid]=check(groups,g.name,c.groups?.includes(gid));}d.append(el('p','Public mode clears group/permission gates. Explicit player blocks still apply. Hidden capes remain visible to entitled players in their in-game selector.','tip'));const row=el('div',undefined,'row');row.append(button('Save changes',async()=>{const restricted=access.value==='restricted';await act('cape_update',{id:c.id,changes:{name:name.value,description:desc.value,category:category.value,author:author.value,access:access.value,enabled:enabled.checked,visible:visible.checked,permission:restricted?permission.value:'',groups:restricted?Object.keys(boxes).filter(g=>boxes[g].checked):[]}},revision);$('editDialog').close();},'primary'),button('Cancel',()=>$('editDialog').close()));d.append(row);$('editDialog').showModal();}
function awardProgress(track,goal=0){
 const player=$('playerTarget').value.trim();
 if(!player)return notify('Choose a player first.',true);
 if(!confirm('Award '+track+(goal?' goal '+goal:'')+' to '+player+'?'))return;
 act('progress_award',{player,track,goal}).catch(()=>{});
}
$('awardGoal').onclick=()=>awardProgress($('rewardTrack').value,Number($('rewardGoal').value));
$('awardContest').onclick=()=>awardProgress('contest');
function playerDetails(){if(!session)return;const target=$('playerTarget').value.trim();let who=target;if(!target.startsWith('xuid:')&&!target.startsWith('uuid:')){const matches=Object.entries(state.players).filter(([id,p])=>p.name.toLowerCase()===target.toLowerCase());who=matches.length===1?matches[0][0]:'';}if(!who){$('playerDetails').textContent='Choose a previously seen player, or enter a verified XUID.';return;}$('playerDetails').textContent=JSON.stringify({identity:who,progress:state.progress?.[who],designs:Object.values(state.designs?.[who]||{}).map(x=>x.name),direct_grants:state.grants[who]||[],explicit_blocks:state.denies[who]||[],groups:Object.entries(state.groups).filter(([id,g])=>id==='base_capes'?!g.excluded?.includes(who):g.members.includes(who)).map(([id])=>id)},null,2);}
async function fileBase(input){const f=input.files[0];if(!f)throw new Error('Choose a PNG first.');if(f.size>262144)throw new Error('PNG exceeds 256 KiB.');const b=await f.arrayBuffer();const bytes=new Uint8Array(b);let s='';for(const c of bytes)s+=String.fromCharCode(c);return btoa(s);}
function renderSubmissions(){$('submissionCards').replaceChildren();for(const [sid,s] of Object.entries(state.submissions).reverse()){const card=el('article',undefined,'card stack');if(s.png_base64)card.append(preview(s.png_base64));card.append(el('span',s.status,'badge'),el('h2',s.name),el('code',sid),el('p',s.description),el('small','Credit: '+(s.author||'none')),el('small','Verified submitter: '+(s.identity||'admin upload')));if(s.preview_error)card.append(el('p',s.preview_error,'error'));if(s.slot)card.append(el('strong','Private design · Slot '+s.slot));
if(s.status==='pending'){const revision=state.revision;
if(s.slot){
card.append(button('Approve for creator',()=>act('approve',{submission:sid},revision),'primary'));
}else{const id=field(card,'New unique cape ID',s.name.toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_+|_+$/g,'').slice(0,48)||'cape_'+sid.slice(-8));const cat=field(card,'Category','Community Creations');const access=field(card,'Access','','select');option(access,'restricted','Restricted');option(access,'public','Public');const groups=field(card,'Group IDs (optional; base_capes is not allowed for submissions)','');const author=check(card,'Grant this specific cape to its verified creator',!!s.identity);author.disabled=!s.identity;const visible=check(card,'Show in catalogue',true);card.append(button('Approve and publish',async()=>{if(!s.png_base64)throw new Error('The uploaded texture failed integrity checks.');if(!confirm('Approve these pixels and publish '+id.value+'?'))return;await act('approve',{submission:sid,id:id.value,category:cat.value,access:access.value,groups:groups.value.split(',').map(v=>v.trim()).filter(Boolean),grant_author:author.checked,visible:visible.checked},revision);},'primary'));}const note=field(card,s.slot?'Revision instructions':'Rejection note','Not approved by staff');card.append(button(s.slot?'Request changes':'Reject',()=>act('reject',{submission:sid,note:note.value},revision),'danger'));}else{card.append(el('p',s.note||''));if(!s.slot&&s.status==='approved'&&!state.capes.some(c=>c.id===s.cape_id))card.append(button('Recover interrupted publication',()=>act('recover_publication',{submission:sid}),'danger'));}$('submissionCards').append(card);}}
function openLogin(){ $('loginError').textContent=''; $('loginDialog').showModal(); $('username').focus(); }
function openPassword(){ $('passwordError').textContent=''; $('passwordDialog').showModal(); }
function clearPrivateView(){
 session=null;state={revision:0,capes:[]};tab='catalogue';pageIndex=0;$('editDialog').close();
 for(const id of ['playerTarget','uploadPlayer','password','oldPassword','newPassword','confirmPassword'])$(id).value='';
 for(const id of ['playerDetails','submissionCards','auditRows','knownPlayers','cards','staffRows','packSummary','credentialText'])$(id).replaceChildren();
 $('passwordDialog').close();$('credentialDialog').close();
}
$('loginButton').onclick=openLogin;$('cancelLogin').onclick=()=>{ $('password').value='';$('loginDialog').close(); };
$('loginForm').onsubmit=async event=>{
 event.preventDefault();$('login').disabled=true;$('loginError').textContent='';
 try{ session=await request('/api/auth/login',{username:$('username').value.trim(),password:$('password').value});$('password').value='';
  if(session.must_change){$('loginDialog').close();openPassword();return;}await refresh();$('loginDialog').close();notify('Signed in as '+session.username+'.');
 }catch(error){$('password').value='';$('loginError').textContent=error.message;session=null;}finally{$('login').disabled=false;}
};
$('passwordButton').onclick=openPassword;$('cancelPassword').onclick=async()=>{ $('passwordDialog').close();if(session?.must_change)await signOut(); };
$('passwordDialog').addEventListener('cancel',()=>{if(session?.must_change)signOut().catch(()=>{});});
$('passwordForm').onsubmit=async event=>{
 event.preventDefault();$('savePassword').disabled=true;
 try{ if($('newPassword').value!==$('confirmPassword').value)throw new Error('The new passwords do not match.');
  await request('/api/auth/password',{old_password:$('oldPassword').value,new_password:$('newPassword').value});clearPrivateView();await refresh();openLogin();$('loginError').textContent='Password changed. Sign in with your new password.';
 }catch(error){$('passwordError').textContent=error.message;}finally{$('savePassword').disabled=false;}
};
async function signOut(){try{await request('/api/auth/logout',{});}catch(error){notify('Could not confirm sign-out: '+error.message,true);return;}clearPrivateView();await refresh();}
$('logout').onclick=()=>signOut().catch(error=>notify(error.message,true));
$('previousPage').onclick=()=>{pageIndex--;renderCards();$('count').scrollIntoView({block:'start'});};
$('nextPage').onclick=()=>{pageIndex++;renderCards();$('count').scrollIntoView({block:'start'});};
$('tabs').onclick=e=>{if(e.target.dataset.tab){setTab(e.target.dataset.tab);if(tab==='staff')refreshStaff().catch(e=>notify(e.message,true));}};$('refresh').onclick=()=>refresh().catch(()=>{});for(const id of ['search','category','accessFilter'])$(id).addEventListener('input',()=>{pageIndex=0;renderCards();});$('playerTarget').addEventListener('input',playerDetails);
for(const op of ['grant','revoke','deny','undeny'])$(op).onclick=()=>act(op,{player:$('playerTarget').value.trim(),cape:$('capeTarget').value}).catch(()=>{});
$('baseGrant').onclick=()=>act('group_add',{player:$('playerTarget').value.trim(),group:'base_capes'}).catch(()=>{});$('baseRevoke').onclick=()=>act('group_remove',{player:$('playerTarget').value.trim(),group:'base_capes'}).catch(()=>{});
$('groupAdd').onclick=()=>act('group_add',{player:$('playerTarget').value.trim(),group:$('groupTarget').value}).catch(()=>{});$('groupRemove').onclick=()=>act('group_remove',{player:$('playerTarget').value.trim(),group:$('groupTarget').value}).catch(()=>{});$('groupCreate').onclick=()=>act('group_create',{group:$('newGroup').value.trim(),name:$('newGroupName').value.trim()}).catch(()=>{});
$('uploadButton').onclick=async()=>{try{const png_base64=await fileBase($('uploadFile'));await act('submit_admin',{png_base64,player:$('uploadPlayer').value.trim(),metadata:{name:$('uploadName').value,description:$('uploadDescription').value,author:$('uploadAuthor').value}});$('uploadFile').value='';}catch(e){notify(e.message,true);}};$('purge').onclick=()=>{if(confirm('Delete reviewed submission history and quarantined copies? Published capes and current access grants remain. Pending submissions are kept.'))act('purge_reviewed',{confirm:true}).catch(()=>{});};
$('export').onclick=()=>{const data={server:state.server,capes:state.capes.map(({png_base64,...entry})=>entry)};const u=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));const a=el('a');a.href=u;a.download='TK_Cape_Catalogue.json';a.click();setTimeout(()=>URL.revokeObjectURL(u),1000);};

function renderPublication(info){
 const body=$('packSummary');body.replaceChildren();
 const labels={state:'Mode',menu:'Menu type',requires_resource_pack:'Artwork pack required',cleanup_state:'Old pack cleanup',world:'Selected world',backup:'Backup directory',message:'Details',image_count:'Image files',pending_images:'Images pending restart',restart_required:'Restart/reconnect needed',contains_ui_overrides:'Custom UI overrides',error:'Publication warning'};
 for(const [key,label] of Object.entries(labels)){if(info[key]!==undefined&&info[key]!==null&&info[key]!=='')body.append(el('p',label+': '+(Array.isArray(info[key])?info[key].join('.'):String(info[key])),key==='error'?'error':''));}
}
function showCredentials(result){$('credentialText').textContent='Username: '+result.username+'\nTemporary password: '+result.temporary_password;$('credentialDialog').showModal();}
$('closeCredentials').onclick=()=>{$('credentialText').textContent='';$('credentialDialog').close();};
$('credentialDialog').addEventListener('close',()=>{$('credentialText').textContent='';});
async function staffAction(data){const result=await request('/api/auth/users',data);if(result.temporary_password)showCredentials(result);else notify('Staff account updated.');try{await refreshStaff();}catch{notify('Account updated. Sign in again after saving any temporary credentials.');}}
async function refreshStaff(){
 const owner=session?.role==='owner';$('staffOwner').hidden=!owner;$('staffOnly').hidden=owner;$('staffRefresh').hidden=!owner;if(!owner)return;
 const users=await request('/api/auth/users');$('staffRows').replaceChildren();
 for(const [name,account] of Object.entries(users)){
  const row=el('article',undefined,'panel stack');row.append(el('h3',name),el('p',account.role+' | '+(account.disabled?'Disabled':'Active')+(account.must_change?' | Password change required':'')));
  row.append(button('Reset password',async()=>{if(confirm('Reset the password and sign out all sessions for '+name+'?'))await staffAction({op:'reset',username:name});}),button(account.disabled?'Enable account':'Disable account',async()=>{if(confirm('Change access for '+name+'?'))await staffAction({op:'disable',username:name,disabled:!account.disabled});}));$('staffRows').append(row);
 }
}
$('staffRefresh').onclick=()=>refreshStaff().catch(error=>notify(error.message,true));
$('createStaff').onclick=()=>staffAction({op:'create',username:$('staffName').value.trim(),role:$('staffRole').value}).catch(error=>notify(error.message,true));
async function initialize(){
 try{session=await request('/api/auth/session');}catch{session=null;}
 if(session?.must_change){openPassword();return;}await refresh();
 if(location.pathname==='/admin'&&!session)openLogin();
}
initialize().catch(error=>notify(error.message,true));
// A small polling response does not overwrite an in-progress edit or review.
setInterval(async()=>{if(!session||session.must_change||document.hidden)return;try{
 const summary=await request('/api/admin/updates');renderPublication(summary.publication||{});
 const reviewButton=$('tabs').querySelector('[data-tab="review"]');reviewButton.textContent=summary.pending?'Submissions ('+summary.pending+')':'Submissions';
 if(summary.revision!==state.revision)notify('New server changes are available. Refresh to load them. Pending reviews: '+summary.pending+'.');
}catch{}},15000);
