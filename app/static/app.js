'use strict';
const $ = s => document.querySelector(s);
const state = {csrf:'', status:{}, tracks:[], workouts:[], prs:[], playlists:[], active:null};
const escapeHtml = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const number = v => Number(v).toLocaleString(undefined,{maximumFractionDigits:1});
const date = v => new Date(v).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'});
let noticeTimer;
let prMode=false, prMix=null;
function sourceLink(t){return t.bpm_reference?.startsWith('https://getsongbpm.com/')?`<a class="track-link" href="${escapeHtml(t.bpm_reference)}" target="_blank" rel="noopener noreferrer">BPM report: GetSongBPM ↗</a>`:'';}
function notice(message, error=false) { clearTimeout(noticeTimer); const el=$('#notice'); el.textContent=message; el.className=error?'error':''; el.hidden=false; noticeTimer=setTimeout(()=>el.hidden=true,14000); }
async function api(path, options={}) {
  const response=await fetch(path,{...options,headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf,...options.headers}});
  let data;
  try{data=await response.json();}catch{throw new Error('Tempo could not complete the request. Your saved mix is kept. Reload and check its status before trying again.');}
  if(!response.ok) {
    const msg=Array.isArray(data.detail)?data.detail.map(x=>`${x.loc.slice(1).join('.')}: ${x.msg}`).join('; '):data.detail;
    const retry=response.headers.get('Retry-After');
    throw new Error((msg||'Request failed')+(retry?` Wait at least ${retry} seconds.`:''));
  }
  return data;
}
const post = (path,data={}) => api(path,{method:'POST',body:JSON.stringify(data)});
async function action(button, fn) { const previous=button.disabled; button.disabled=true; try { await fn(); } catch(e) {notice(e.message,true);} finally {button.disabled=previous;} }
function tab(name) {
  document.querySelectorAll('.view').forEach(v=>v.hidden=v.id!==name);
  document.querySelectorAll('.tab').forEach(b=>{const on=b.dataset.tab===name;b.classList.toggle('active',on);if(on)b.setAttribute('aria-current','page');else b.removeAttribute('aria-current');});
}
document.querySelectorAll('.tab').forEach(b=>b.addEventListener('click',()=>tab(b.dataset.tab)));
function trackLink(t) { return t.spotify_id?`<a class="track-link" href="https://open.spotify.com/track/${escapeHtml(t.spotify_id)}" target="_blank" rel="noopener noreferrer"><img class="spotify-wordmark" src="/static/assets/spotify-logo-white.svg" alt="Spotify"> Open track ↗</a>`:''; }
function tempo(t) { return t.bpm==null?'Unknown':number(t.bpm); }
async function refresh() {
  [state.tracks,state.workouts,state.prs,state.playlists]=await Promise.all(['/api/tracks','/api/workouts','/api/prs','/api/playlists'].map(p=>api(p)));
  renderTracks();renderHistory();renderSelect();renderMixReadiness();renderReferences();
}
function renderSelect() {
  const selected=$('#set-track').value;
  $('#set-track').innerHTML='<option value="">No music attached</option>'+state.tracks.map(t=>`<option value="${t.id}">${escapeHtml(t.title)} — ${escapeHtml(t.artist)}</option>`).join('');
  $('#set-track').value=selected;
  $('#set-track-attribution').hidden=!state.tracks.some(t=>t.spotify_id);
  $('#capture-check').disabled=!state.status.spotify_connected;
}
function renderTracks() {
  const query=(state.catalogFilter||'').toLowerCase();
  const visible=state.tracks.filter(t=>(t.title+' '+t.artist+' '+t.genre).toLowerCase().includes(query));
  $('#demo-button').hidden=state.tracks.length>0;
  $('#track-list').innerHTML=visible.length?visible.map((t,i)=>`<article class="track-card">${t.spotify_id?'':`<div class="album-art art-${i%4}" aria-hidden="true"></div>`}<h3>${escapeHtml(t.title)} ${t.favorite?'♡':''}</h3><p class="artist">${escapeHtml(t.artist)}</p><div class="tempo">${t.bpm==null?'♩':tempo(t)}${t.bpm!=null?'<small>BPM</small>':''}</div><div class="source">${t.bpm_reference?'Reported BPM · estimated':t.bpm_source==='user'?'Entered by you':t.bpm_source==='estimated'?'Estimated · unverified':'Ready for your mix'}</div>${sourceLink(t)}${trackLink(t)}<div class="card-bottom"><span class="muted">${escapeHtml(t.genre||'No genre tag')}${t.avoided?' · Excluded':''}${t.explicit?' · Explicit':''}</span><button class="text-button" data-edit="${t.id}">Edit ↗</button></div></article>`).join(''):'<div class="empty panel"><h3>No tracks here yet.</h3><p>Add a track, try the sample catalog, or clear your search to see the rest of your library.</p></div>';
  document.querySelectorAll('[data-edit]').forEach(b=>b.onclick=()=>editTrack(state.tracks.find(t=>t.id===Number(b.dataset.edit))));
}
async function openWorkout(wid) { state.active=await api('/api/workouts/'+wid);renderWorkout();tab('train'); }
function renderWorkout() {
  const w=state.active, live=w&&!w.ended_at;
  document.body.classList.toggle('has-session',!!w);
  $('#dock-title').textContent=w?w.name:'Ready for your next session?';
  $('#dock-detail').textContent=w?`${w.sets.length} sets logged · ${live?'In progress':'Session complete'}`:'Find your rhythm. Log your first set.';
  $('#start-form').hidden=!!live;
  $('#active-workout').hidden=!live;
  $('#workout-title').textContent=w?w.name:'Ready when you are.';
  $('#session-state').textContent=live?'IN PROGRESS':w?'COMPLETE':'NOT STARTED';
  $('#set-count').textContent=w?`${w.sets.length} ${w.sets.length===1?'set':'sets'} logged`:'';
  $('#sets-list').innerHTML=(w?.sets||[]).map((s,i)=>`<div class="set-row"><div><strong>${i+1}. ${escapeHtml(s.exercise)}</strong>${s.is_pr?'<span class="pr-tag">PR AT LOG TIME</span>':''}${s.pr_attempt?'<span class="pr-tag">PR ATTEMPT</span>':''}<small>${s.reps} reps × ${number(s.weight_kg)} kg · ${escapeHtml(s.phase)}</small><small>${s.track_title?'♩ '+escapeHtml(s.track_title)+' — '+escapeHtml(s.track_artist):'No track attached'}${s.association==='spotify_snapshot'?' · Spotify snapshot':s.association==='manual'?' · Manually linked':''}</small>${s.spotify_id?`<a class="track-link" href="https://open.spotify.com/track/${escapeHtml(s.spotify_id)}" target="_blank" rel="noopener noreferrer"><img class="spotify-wordmark" src="/static/assets/spotify-logo-white.svg" alt="Spotify"> Open track ↗</a>`:''}</div><button class="icon-button" data-delete-set="${s.id}" aria-label="Delete set ${i+1}">×</button></div>`).join('');
  document.querySelectorAll('[data-delete-set]').forEach(b=>b.onclick=()=>action(b,async()=>{await api('/api/sets/'+b.dataset.deleteSet,{method:'DELETE'});await openWorkout(w.id);await refresh();}));
}
$('#start-form').onsubmit=e=>{e.preventDefault();action(e.submitter,async()=>{const data=new FormData(e.target);const w=await post('/api/workouts',{name:data.get('name')});await openWorkout(w.id);await refresh();notice('Session started. Let’s put in the work.');});};
$('#set-form').onsubmit=e=>{e.preventDefault();action(e.submitter,async()=>{const f=new FormData(e.target);const result=await post(`/api/workouts/${state.active.id}/sets`,{exercise:f.get('exercise'),reps:Number(f.get('reps')),weight:Number(f.get('weight')),unit:f.get('unit'),phase:f.get('phase'),track_id:f.get('track_id')?Number(f.get('track_id')):null,capture_spotify:f.has('capture_spotify'),pr_attempt:f.has('pr_attempt')});endPrMode();await openWorkout(state.active.id);await refresh();notice(result.warning||(result.is_pr?'New personal weight record. Set saved!':'Set logged.'),!!result.warning);});};
$('#finish-button').onclick=e=>action(e.target,async()=>{await post(`/api/workouts/${state.active.id}/finish`);endPrMode();await openWorkout(state.active.id);await refresh();notice('Session complete. Nice work showing up.');});
$('#capture-check').onchange=e=>{if(e.target.checked)$('#set-track').value='';};
$('#set-track').onchange=e=>{if(e.target.value)$('#capture-check').checked=false;};
$('#demo-button').onclick=e=>action(e.target,async()=>{const data=await post('/api/demo');await refresh();notice(data.message);tab('music');});
let spotifyPurpose='read';
let spotifyUiEpoch=0;
function showSpotifyConsent(purpose='read', playlistId=null){
  spotifyPurpose=purpose;
  $('#spotify-consent-form').reset();
  $('#spotify-consent-title').textContent=purpose==='import'?'Enable playlist reading':purpose==='export'?'Enable private playlist export':'Before you connect';
  $('#spotify-permission-summary').textContent=purpose==='import'?'Spotify will ask to read your private playlists. Tempo imports only the playlist link you submit. It does not change that playlist. Return here and choose Use this playlist after approval.':purpose==='export'?
    'Spotify will ask to manage your private playlists. This permission can affect any private playlist; Tempo only writes to playlists it creates. After approval, review your saved mix and click Save to Spotify again.':
    'Spotify handles login. This initial connection only reads your currently playing content. Private-playlist write permission is requested separately if you choose to export.';
  $('#spotify-setup-note').hidden=state.status.spotify_configured;
  $('#spotify-consent-submit').disabled=!state.status.spotify_configured;
  if(playlistId)sessionStorage.setItem('tempo_resume_mix',String(playlistId));
  $('#spotify-consent-dialog').showModal();
}
$('#close-spotify-consent').onclick=()=>$('#spotify-consent-dialog').close();
$('#spotify-consent-form').onsubmit=e=>{e.preventDefault();action(e.submitter,async()=>{
  const f=new FormData(e.target);
  await post('/api/spotify/consent',{terms_accepted:f.has('terms_accepted'),privacy_accepted:f.has('privacy_accepted'),data_use_accepted:f.has('data_use_accepted')});
  window.location.href='/auth/spotify/login?purpose='+spotifyPurpose;
});};
async function disconnectSpotify(button){
  if(!confirm('Disconnect and delete Spotify tokens, linked tracks, set-to-song associations and affected local mixes? Your workout sets and manually entered tracks without Spotify links will stay. Exported Spotify playlists stay in Spotify.'))return;
  spotifyUiEpoch++;endPrMode();prMix=null;$('#pr-mode-tracks').innerHTML='';$('#pr-playlist-link').hidden=true;$('#pr-playlist-link').removeAttribute('href');
  await action(button,async()=>{
    await post('/api/spotify/disconnect');
    $('#search-results').innerHTML='';$('#now-title').textContent='Spotify disconnected';
    $('#now-artist').textContent='Spotify-linked local data was removed. Your workout sets remain.';
    $('#now-link').hidden=true;$('#now-link').removeAttribute('href');$('.now-art').hidden=false;$('#capture-check').checked=false;
    $('#mix-results').innerHTML='<div class="empty panel"><h3>Build a fresh mix.</h3><p>Spotify-linked local data was removed when you disconnected.</p></div>';
    sessionStorage.removeItem('tempo_resume_mix');sessionStorage.removeItem('tempo_reference_url');$('#reference-url').value='';
    await loadStatus();await refresh();
    if(state.active){state.active=await api('/api/workouts/'+state.active.id);renderWorkout();}
    notice('Disconnected and removed Spotify-linked local data. Revoke the grant in Spotify account settings too.');
  });
}
$('#spotify-button').onclick=e=>state.status.spotify_connected?disconnectSpotify(e.currentTarget):showSpotifyConsent();
$('#spotify-consent-disconnect').onclick=async e=>{await disconnectSpotify(e.currentTarget);$('#spotify-consent-dialog').close();};
$('#current-button').onclick=e=>action(e.target,async()=>{const epoch=spotifyUiEpoch;const t=await api('/api/spotify/current');if(epoch!==spotifyUiEpoch)return;$('.now-art').hidden=!!t;$('#now-title').textContent=t?t.title:'Nothing playing right now.';$('#now-link').hidden=!t?.spotify_id;if(t?.spotify_id)$('#now-link').href='https://open.spotify.com/track/'+t.spotify_id;$('#now-artist').textContent=t?t.artist:'Start a non-local song in Spotify, then try again.';});
let taps=[];
function resetTaps(){taps=[];$('#tap-label').textContent='Tap at least 5 times';}
function editTrack(t=null) {
  $('#track-source-attribution').innerHTML=t?.spotify_id?trackLink(t):'';
  const f=$('#track-form');f.reset();$('#track-extra-details').open=false;resetTaps();$('#dialog-error').textContent='';$('#track-dialog-title').textContent=t?'Edit track':'Add a track';
  for(const key of ['id','title','artist','spotify_id','bpm','bpm_source','genre','pr_fit'])f.elements[key].value=t?.[key]??(key==='bpm_source'?'unknown':key==='pr_fit'?'unrated':'');
  for(const key of ['title','artist','spotify_id','minutes'])f.elements[key].readOnly=!!t?.spotify_id;
  f.elements.explicit.disabled=!!t?.spotify_id;
  for(const key of ['favorite','avoided','explicit','pr_anchor','pr_rejected'])f.elements[key].checked=!!t?.[key];
  f.elements.minutes.value=t?Math.round(t.duration_ms/600)/100:3;
  f.elements.pr_cue.value=t?.pr_cue_seconds==null?'':`${Math.floor(t.pr_cue_seconds/60)}:${String(t.pr_cue_seconds%60).padStart(2,'0')}`;
  $('#track-dialog').showModal();
}
$('#add-track-button').onclick=()=>editTrack();
$('#close-dialog').onclick=()=>$('#track-dialog').close();
$('#track-bpm').oninput=e=>{$('#tempo-source').value=e.target.value?'user':'unknown';};
$('#tap-button').onclick=()=>{const n=performance.now();if(taps.length&&n-taps.at(-1)>2500)resetTaps();taps.push(n);taps=taps.slice(-17);if(taps.length>=5){const intervals=taps.slice(1).map((v,i)=>v-taps[i]).sort((a,b)=>a-b);const median=intervals[Math.floor(intervals.length/2)];const bpm=Math.round(600000/median)/10;if(bpm>=30&&bpm<=300){$('#track-bpm').value=bpm;$('#tempo-source').value='estimated';$('#tap-label').textContent=`${bpm} BPM · ${taps.length} taps · estimate`;}else $('#tap-label').textContent='Tap more slowly or reset';}else $('#tap-label').textContent=`${taps.length} / 5 taps`;};
$('#tap-reset').onclick=resetTaps;
$('#track-form').onsubmit=async e=>{
  e.preventDefault();const b=e.submitter;b.disabled=true;$('#dialog-error').textContent='';
  try{const f=new FormData(e.target), id=f.get('id');const payload={title:f.get('title'),artist:f.get('artist'),spotify_id:f.get('spotify_id')||null,bpm:f.get('bpm')?Number(f.get('bpm')):null,bpm_source:f.get('bpm')?f.get('bpm_source'):'unknown',genre:f.get('genre'),pr_fit:f.get('pr_fit'),duration_ms:Math.round(Number(f.get('minutes')||3)*60000),favorite:f.has('favorite'),avoided:f.has('avoided'),explicit:e.target.elements.explicit.checked,pr_anchor:f.has('pr_anchor'),pr_rejected:f.has('pr_rejected'),pr_cue_seconds:parsePrCue(f.get('pr_cue'))};await api('/api/tracks'+(id?'/'+id:''),{method:id?'PUT':'POST',body:JSON.stringify(payload)});$('#track-dialog').close();await refresh();notice('Track saved.');}catch(err){$('#dialog-error').textContent=err.message;}finally{b.disabled=false;}
};
$('#search-form').onsubmit=e=>{e.preventDefault();action(e.submitter,async()=>{const epoch=spotifyUiEpoch;const results=await api('/api/spotify/search?q='+encodeURIComponent(new FormData(e.target).get('q')));if(epoch!==spotifyUiEpoch)return;$('#search-results').innerHTML=results.length?results.map(t=>`<div class="search-result"><div><strong>${escapeHtml(t.title)}</strong><small>${escapeHtml(t.artist)} · BPM unknown</small>${trackLink(t)}</div><button class="secondary" data-import="${escapeHtml(t.spotify_id)}">Add ＋</button></div>`).join(''):'<p class="hint">No tracks found.</p>';document.querySelectorAll('[data-import]').forEach(b=>b.onclick=()=>action(b,async()=>{const t=await post('/api/spotify/import',{spotify_id:b.dataset.import});await refresh();editTrack(t);notice('Added from Spotify. Ready for your mix—no BPM needed.');}));});};
$('#mix-phase').onchange=e=>{const values={'heavy':150,'warm-up':110,'cooldown':85};$('#target-bpm').value=values[e.target.value];renderMixReadiness();};
$('#mix-form').onsubmit=e=>{e.preventDefault();action(e.submitter,async()=>{const f=new FormData(e.target);const payload={name:f.get('name'),phase:f.get('phase'),match_tempo:f.has('match_tempo'),target_bpm:f.has('match_tempo')?Number(f.get('target_bpm')):null,tolerance:f.has('match_tempo')?Number(f.get('tolerance')):20,count:Number(f.get('count')),preferred_artists:f.get('preferred_artists').split(','),preferred_genres:f.get('preferred_genres').split(','),allow_explicit:f.has('allow_explicit'),include_unknown:f.has('include_unknown'),include_estimated:f.has('include_estimated')};const p=await post('/api/playlists',payload);renderMix(p);await refresh();notice('Your mix is ready.');});};

function renderMixReadiness(){
  $('#tempo-options').disabled=!$('#match-tempo').checked;
  const empty=state.tracks.length===0;
  $('#mix-onboarding').hidden=!empty;
  $('#build-mix-button').disabled=empty;
  if(empty){
    $('#mix-catalog-status').textContent='Add your music or try the fictional sample tracks above to get started.';
    return;
  }
  const f=new FormData($('#mix-form'));
  const target=Number(f.get('target_bpm')), tolerance=Number(f.get('tolerance'));
  const eligible=state.tracks.filter(t=>!t.avoided&&(f.has('allow_explicit')||!t.explicit));
  if(!f.has('match_tempo')){
    $('#build-mix-button').disabled=eligible.length===0;
    $('#mix-catalog-status').textContent=eligible.length?`${eligible.length} ${eligible.length===1?'song':'songs'} ready. No BPM needed.`:'All songs are excluded. Change your lyric preference or unexclude songs in Music library.';
    return;
  }
  const unknown=eligible.filter(t=>t.bpm==null).length;
  const matches=eligible.filter(t=>t.bpm==null?f.has('include_unknown'):((f.has('include_estimated')||t.bpm_source!=='estimated')&&Math.abs(t.bpm-target)<=tolerance)).length;
  $('#build-mix-button').disabled=matches===0;
  const message=matches?`${matches} matching ${matches===1?'track':'tracks'} in your library.`:
    unknown===eligible.length&&unknown>0?'Your tracks need BPM values. Edit them in Music library, or enable “Append tracks with unknown BPM” to build an unfiltered mix.':
    'No tracks match these filters. Widen the BPM range, include estimates, or review your excluded tracks.';
  $('#mix-catalog-status').textContent=message;
}
$('#match-tempo').onchange=()=>{$('#tempo-options').disabled=!$('#match-tempo').checked;renderMixReadiness();};
$('#mix-form').addEventListener('input',renderMixReadiness);
$('#mix-form').addEventListener('change',renderMixReadiness);
$('#mix-add-music').onclick=()=>{tab('music');editTrack();};
$('#mix-try-samples').onclick=e=>action(e.currentTarget,async()=>{
  await post('/api/demo');
  await refresh();
  notice('Fictional sample tracks added. Choose your workout phase, then select Build my mix.');
  $('#mix-form').scrollIntoView({block:'start'});
});

function confirmPlaylistSave(message, title="Save your playlist", label="Save playlist"){
  $("#playlist-save-title").textContent=title;$("#confirm-playlist-save").textContent=label;
  const d=$('#playlist-save-dialog');$('#playlist-save-summary').textContent=message;
  return new Promise(resolve=>{
    const finish=ok=>{d.close();resolve(ok);};
    $('#cancel-playlist-save').onclick=()=>finish(false);
    $('#confirm-playlist-save').onclick=()=>finish(true);
    d.oncancel=e=>{e.preventDefault();finish(false);};
    d.showModal();
  });
}
function renderMix(p){
  const exportable=p.tracks.filter(t=>t.spotify_id).length;
  const needsUpdate=!!p.spotify_id&&p.export_status==='filling';
  const locked=p.export_status==='locked', uncertain=p.export_status==='creating';
  const canCopy=locked||p.export_status==='complete';
  $('#mix-results').innerHTML=`<div class="panel"><div class="panel-heading"><div><span class="eyebrow">YOUR PERSONAL MIX</span><h2>${escapeHtml(p.name)}</h2></div><span class="chip">${p.tracks.length} TRACKS</span></div><p class="hint">${escapeHtml(p.phase)} · ${p.criteria.match_tempo===false?(p.criteria.kind==='heavy-first-v1'?'Your PR picks + optional discoveries · No BPM needed':'Favorites + preferences · No BPM needed'):`Target ${p.criteria.effective_target_bpm} ± ${p.criteria.tolerance} BPM`} · ~${Math.round(p.tracks.reduce((n,t)=>n+t.duration_ms,0)/60000)} min</p>${p.criteria.pr_attempt_only&&p.criteria.kind!=='heavy-first-v1'?'<p class="friendly-note">For PR attempts · Start manually in Spotify. <a class="track-link" href="https://getsongbpm.com/about" target="_blank" rel="noopener noreferrer">BPM data: GetSongBPM</a> · <a class="track-link" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a> · Reported estimates</p>':''}${p.warnings.map(w=>`<p class="warning">${escapeHtml(w)}</p>`).join('')}${p.tracks.map((t,i)=>`<div class="mix-track"><span class="order">${String(i+1).padStart(2,'0')}</span><div class="info"><strong>${escapeHtml(t.title)}</strong><small>${escapeHtml(t.artist)}</small><small>${escapeHtml(t.reason)}</small>${sourceLink(t)}${trackLink(t)}${p.criteria.pr_attempt_only?prFeedback(t):''}</div>${p.criteria.match_tempo===false?'':`<div class="bpm">${tempo(t)}<small>${t.bpm==null?'TEMPO':escapeHtml(t.bpm_source).toUpperCase()+' BPM'}</small></div>`}</div>`).join('')}<div class="mix-actions">${p.criteria.kind==='heavy-first-v1'?'<button class="secondary" id="use-heavy-pr">Use for my next PR attempt</button>':''}<a class="secondary" href="/api/playlists/${p.id}/csv">Download CSV ↓</a>${uncertain?'<button id="release-mix" class="secondary">I checked Spotify · release draft</button>':''}${needsUpdate?'<button id="protect-mix" class="secondary">Stop this save · protect playlist</button>':''}${canCopy?'<button id="copy-mix" class="secondary">Make a separate test copy ↗</button>':''}<button id="export-spotify" class="primary" ${locked||uncertain||p.export_status==='complete'?'disabled':''}>${locked?'Protected playlist':uncertain?'Check Spotify before retrying':p.export_status==='complete'?'Saved to Spotify':needsUpdate?'Retry saving this playlist ↗':'Save privately to Spotify ↗'}</button></div><p class="hint">${exportable} of ${p.tracks.length} tracks have Spotify IDs. Only those tracks can be exported. ${p.spotify_url&&p.export_status==='complete'?`<a class="track-link" href="${escapeHtml(p.spotify_url)}" target="_blank" rel="noopener noreferrer"><img class="spotify-wordmark" src="/static/assets/spotify-logo-white.svg" alt="Spotify"> Open saved playlist ↗</a>`:''}</p></div>`;
  if($('#use-heavy-pr'))$('#use-heavy-pr').onclick=()=>showHeavyAttempt(p);
  if($('#release-mix'))$('#release-mix').onclick=e=>action(e.currentTarget,async()=>{if(!await confirmPlaylistSave('Check your Spotify library first: the earlier request may already have created a playlist. Releasing this local draft does not delete or change Spotify. Saving a separate copy later could create a duplicate. Have you checked?','Release uncertain draft','I checked Spotify · release draft'))return;const released=await post(`/api/playlists/${p.id}/abandon`,{checked_spotify:true});await refresh();renderMix(released);notice('Draft released locally. You can now make a separate copy.');});
  if($('#protect-mix'))$('#protect-mix').onclick=e=>action(e.currentTarget,async()=>{if(!await confirmPlaylistSave('Stop this pending save? The existing Spotify playlist stays as it is. A separate copy can be created afterward; it may duplicate a playlist already in Spotify.','Protect this playlist','Protect playlist'))return;const protectedMix=await post(`/api/playlists/${p.id}/protect`);await refresh();renderMix(protectedMix);notice('Spotify playlist protected. No tracks were changed.');});
  if($('#copy-mix'))$('#copy-mix').onclick=e=>action(e.currentTarget,async()=>{const copy=await post(`/api/playlists/${p.id}/copy`);await refresh();renderMix(copy);if(copy.criteria.pr_attempt_only){prMix=copy;setPrPlaylistLink(copy);}notice('Separate test copy ready. Save it to Spotify to create a new private playlist.');});
  $('#export-spotify').onclick=e=>action(e.target,async()=>{if(!state.status.spotify_can_export){showSpotifyConsent('export',p.id);return;}if(!await confirmPlaylistSave(`Saving requires Spotify access. ${needsUpdate?'Finish saving to the same Spotify playlist':'Create a new private Spotify playlist'}: “${p.name}” with ${exportable} tracks? ${needsUpdate?'This retries the pending save without creating another playlist. ':''} ${p.tracks.length-exportable} local-only tracks will be skipped.`))return;let r;try{r=await post(`/api/playlists/${p.id}/spotify`);}catch(error){await refresh();const pending=state.playlists.find(x=>x.id===p.id);if(pending)renderMix(pending);throw error;}await refresh();const saved=state.playlists.find(x=>x.id===p.id);renderMix(saved);if(saved.criteria.pr_attempt_only){prMix=saved;setPrPlaylistLink(saved);}notice(`Saved ${r.exported} tracks to Spotify; ${r.skipped} local tracks skipped.`);});
}
function renderHistory(){
  const sets=state.workouts.reduce((n,w)=>n+w.set_count,0), volume=state.workouts.reduce((n,w)=>n+w.volume_kg,0);
  $('#stats-row').innerHTML=`<div class="stat"><strong>${state.workouts.length}</strong><span>Workouts logged</span></div><div class="stat"><strong>${sets}</strong><span>Total sets</span></div><div class="stat"><strong>${number(volume)}</strong><span>Volume · kg × reps</span></div>`;
  $('#prs-list').innerHTML=state.prs.length?state.prs.map(p=>`<div class="track-card"><h3>${escapeHtml(p.exercise)}</h3><div class="tempo">${number(p.max_weight_kg)}<small>kg · heaviest set</small></div><p class="hint">${p.estimated_1rm_kg!=null?'Estimated 1RM: '+number(p.estimated_1rm_kg)+' kg (Epley, ≤12 reps)':'No 1RM estimate for sets above 12 reps'}<br>${p.sets} logged sets</p></div>`).join(''):'<p class="hint">Your records will appear after your first set.</p>';
  $('#history-list').innerHTML=state.workouts.length?state.workouts.map(w=>`<div class="history-row"><div><strong>${escapeHtml(w.name)}</strong><small>${date(w.started_at)} · ${w.set_count} sets · ${w.ended_at?'Complete':'In progress'}</small></div><div class="history-actions"><button class="text-button" data-open-workout="${w.id}">${w.ended_at?'View':'Resume'} ↗</button><button class="icon-button" data-delete-workout="${w.id}" aria-label="Delete workout">×</button></div></div>`).join(''):'<p class="hint">Start your first session to build your history.</p>';
  document.querySelectorAll('[data-open-workout]').forEach(b=>b.onclick=()=>action(b,()=>openWorkout(Number(b.dataset.openWorkout))));
  document.querySelectorAll('[data-delete-workout]').forEach(b=>b.onclick=()=>action(b,async()=>{if(!confirm('Delete this workout and all its sets?'))return;await api('/api/workouts/'+b.dataset.deleteWorkout,{method:'DELETE'});if(state.active?.id===Number(b.dataset.deleteWorkout)){state.active=null;renderWorkout();}await refresh();}));
  $('#saved-mixes').innerHTML=state.playlists.length?state.playlists.map(p=>`<div class="history-row"><div><strong>${escapeHtml(p.name)}</strong><small>${date(p.created_at)} · ${p.tracks.length} tracks · ${escapeHtml(p.export_status)}</small></div><button class="text-button" data-open-mix="${p.id}">View mix ↗</button></div>`).join(''):'<p class="hint">Build a mix in Playlist studio to save it here.</p>';
  document.querySelectorAll('[data-open-mix]').forEach(b=>b.onclick=()=>{renderMix(state.playlists.find(p=>p.id===Number(b.dataset.openMix)));tab('mix');});
}
$('#clear-data').onclick=e=>action(e.target,async()=>{if(!confirm('Permanently delete this browser profile, Spotify tokens, workouts, tracks, and local playlists? Spotify playlists already exported will remain in Spotify.'))return;await api('/api/data',{method:'DELETE'});sessionStorage.removeItem('tempo_reference_url');sessionStorage.removeItem('tempo_resume_mix');localStorage.removeItem('tempo_heavy_choices');window.location.reload();});
function setPrPlaylistLink(p){const el=$('#pr-playlist-link');el.hidden=!p?.spotify_url||p.export_status!=='complete';if(p?.spotify_url&&p.export_status==='complete')el.href=p.spotify_url;else el.removeAttribute('href');}
function endPrMode(){prMode=false;$('#set-pr-attempt').checked=false;$('#pr-attempt-panel').hidden=true;$('#pr-attempt-button').textContent='PR attempt ↗';}
function armPrMode(){prMode=true;$('#set-pr-attempt').checked=true;$('#set-form').elements.phase.value='heavy';$('#pr-attempt-panel').hidden=false;$('#pr-attempt-button').textContent='PR mode active ↗';}
$('#set-pr-attempt').onchange=e=>{if(e.target.checked)$('#set-form').elements.phase.value='heavy';};
$('#set-form').elements.phase.addEventListener('change',e=>{if(e.target.value!=='heavy')endPrMode();});
$('#end-pr-attempt').onclick=endPrMode;
$('#pr-open-workout').onclick=()=>{tab('train');$('#train').scrollIntoView({block:'start'});};
$('#pr-review-mix').onclick=()=>{if(prMix){renderMix(prMix);tab('mix');$('#mix-results').scrollIntoView({block:'start'});}};
$('#pr-attempt-button').onclick=e=>action(e.currentTarget,async()=>{
  if(!state.status.spotify_connected){showSpotifyConsent();notice('Connect Spotify first so Tempo can find the original recordings.');return;}
  armPrMode();$('#pr-mode-status').textContent='Finding the original recordings for your fast PR mix…';$('#pr-mode-tracks').innerHTML='';$('#pr-review-mix').hidden=true;setPrPlaylistLink(null);
  $('#pr-attempt-panel').scrollIntoView({block:'start'});
  const epoch=spotifyUiEpoch;
  try{
    const p=await post('/api/playlists/pr-attempt',{genre:$('#pr-genre').value,strict_tempo:$('#pr-strict').checked,wildcards:$('#pr-wildcards').checked,tested_only:$('#pr-tested').checked,allow_explicit:$('#pr-explicit').checked});if(epoch!==spotifyUiEpoch||!prMode)return;
    prMix=p;setPrPlaylistLink(p);await refresh();
    $('#pr-mode-status').textContent=`${p.tracks.length} tracks ready · ${p.criteria.style}${p.criteria.discovery.wildcards?' with up to one wildcard':''} · familiar picks + album cuts. ${p.criteria.discovery.strict_tempo?'Reported 150–220 BPM filter.':'Broader tempo selection; slower beats can appear.'} Your next logged set is marked as a PR attempt, then PR mode ends.${p.export_status==='creating'?' Check Spotify; saving this preset is paused because the earlier result is uncertain.':p.spotify_id&&p.export_status==='filling'?' Review the mix to finish the pending Spotify save.':''}`;
    $('#pr-mode-tracks').innerHTML=p.tracks.map(t=>`<div class="pr-song"><div><strong>${escapeHtml(t.title)}</strong><small>${escapeHtml(t.artist)} · ${tempo(t)} BPM reported</small><small>${escapeHtml(p.criteria.editorial_tracks?.[t.id]?.role||'Curated pick')} · ${escapeHtml(p.criteria.editorial_tracks?.[t.id]?.sound||'Curated sound')}</small>${sourceLink(t)}${trackLink(t)}<label>PR feel<select data-pr-fit="${t.id}"><option value="not-for-pr" ${t.pr_rejected?'selected':''}>Not for my PR</option><option value="unrated" ${t.pr_fit==='unrated'&&!t.pr_rejected?'selected':''}>Not rated yet</option><option value="works" ${t.pr_fit==='works'?'selected':''}>Works for my PR</option><option value="too-slow" ${t.pr_fit==='too-slow'?'selected':''}>Too slow / too much downtime</option></select></label></div></div>`).join('')+'<p class="hint">BPM data: GetSongBPM · <a class="track-link" href="https://creativecommons.org/licenses/by/4.0/" target="_blank" rel="noopener noreferrer">CC BY 4.0</a>. Not measured by Tempo; intros and breakdowns can differ. No unknown-tempo songs are included. Familiar / album-cut labels are editorial; play counts are not verified.</p>';
    document.querySelectorAll('[data-pr-fit]').forEach(el=>{let saved=el.value;el.onchange=()=>action(el,async()=>{try{await api(`/api/tracks/${el.dataset.prFit}/pr-fit`,{method:'PATCH',body:JSON.stringify({pr_fit:el.value})});saved=el.value;await refresh();notice('Preference saved for your next mix. This playlist stays unchanged.');}catch(error){el.value=saved;throw error;}});});
    $('#pr-review-mix').hidden=false;notice('PR mix ready. Open a track in Spotify, then log your attempt.');
  }catch(err){if(epoch===spotifyUiEpoch){endPrMode();notice(err.message,true);}}
});
async function loadStatus(){state.status=await api('/api/status');state.csrf=state.status.csrf;$('#spotify-button').textContent=state.status.spotify_connected?'Disconnect Spotify':'Connect Spotify ↗';$('#connection-label').textContent=state.status.spotify_connected?'Connected · '+(state.status.spotify_name||'Spotify'):'Your personal workspace';renderSelect();}
(async()=>{try{await loadStatus();await refresh();const live=state.workouts.find(w=>!w.ended_at);if(live)await openWorkout(live.id);$('#session-date').textContent=new Date().toLocaleDateString(undefined,{weekday:'short',month:'long',day:'numeric'});const status=new URLSearchParams(location.search).get('spotify');if(status)notice(status==='connected'?'Spotify connected. Play music in Spotify, then log your next set.':'Spotify connection was cancelled.',status!=='connected');const resumeId=Number(sessionStorage.getItem('tempo_resume_mix'));if(resumeId&&state.status.spotify_can_export){const saved=state.playlists.find(p=>p.id===resumeId);if(saved){renderMix(saved);tab('mix');notice('Export permission enabled. Review your mix, then select Save privately to Spotify.');}sessionStorage.removeItem('tempo_resume_mix');}if(location.search)history.replaceState(null,'','/');}catch(e){notice(e.message,true);}})();

document.querySelectorAll('[data-phase]').forEach(b=>b.onclick=()=>{const phase=b.dataset.phase;$('#mix-phase').value=phase;$('#target-bpm').value=({'heavy':150,'warm-up':110,'cooldown':85})[phase];$('#mix-form').elements.name.value=({'heavy':'My heavy lifting mix','warm-up':'My warm-up mix','cooldown':'My cooldown mix'})[phase];tab('mix');renderMixReadiness();$('#mix-form').scrollIntoView({block:'start'});});
$('#rail-library').onclick=()=>tab('music');
$('#dock-workout').onclick=()=>{tab('train');$('#train').scrollIntoView({block:'start'});};

$('#catalog-search').onsubmit=e=>{e.preventDefault();state.catalogFilter=$('#catalog-query').value.trim();renderTracks();tab('music');$('#music').scrollIntoView({block:'start'});};
$('#catalog-query').oninput=e=>{if(!e.target.value){state.catalogFilter='';renderTracks();}};

const themes={
  pulse:{name:'Pulse Green',headline:'Your next set.<br><em>Your soundtrack.</em>',subtitle:'A personal mix for the work you put in.',caption:'YOUR SOUND. YOUR SESSION.'},
  violet:{name:'Afterhours',headline:'Stay late.<br><em>Go all in.</em>',subtitle:'Deep focus. Electric sound. A session that’s yours.',caption:'ENTER YOUR OWN ORBIT'},
  heat:{name:'Heatwave',headline:'Bring the heat.<br><em>Feel the rhythm.</em>',subtitle:'Turn up the warmth. Let the rhythm do its thing.',caption:'WARMTH IN MOTION'},
  volt:{name:'Volt',headline:'All energy.<br><em>One more rep.</em>',subtitle:'A fresh frequency for the work ahead.',caption:'KEEP THE CURRENT MOVING'}
};
function applyTheme(theme){
  if(!themes[theme])theme='pulse';
  document.body.dataset.theme=theme;
  try{localStorage.setItem('tempo_design',theme);}catch(e){}
  document.querySelector('.hero h1').innerHTML=themes[theme].headline;
  document.querySelector('.hero p').textContent=themes[theme].subtitle;
  document.querySelector('.cover-caption').textContent=themes[theme].caption;
  $('#design-button').title='Current design: '+themes[theme].name;
  document.querySelectorAll('[data-select-theme]').forEach(b=>{const on=b.dataset.selectTheme===theme;b.classList.toggle('selected',on);b.setAttribute('aria-pressed',String(on));});
}
let preferredDesign='pulse';
try{preferredDesign=new URLSearchParams(location.search).get('theme')||localStorage.getItem('tempo_design')||'pulse';}catch(e){}
applyTheme(preferredDesign);
$('#design-button').onclick=()=>$('#design-dialog').showModal();
$('#close-design-dialog').onclick=()=>$('#design-dialog').close();
document.querySelectorAll('[data-select-theme]').forEach(b=>b.onclick=()=>{applyTheme(b.dataset.selectTheme);$('#design-dialog').close();});

function prFeedback(t){return `<label>PR feel<select data-taste-feedback="${t.id}"><option value="unrated" ${!t.pr_rejected&&t.pr_fit==='unrated'?'selected':''}>Not rated</option><option value="works" ${!t.pr_rejected&&t.pr_fit==='works'?'selected':''}>Works for my PR</option><option value="not-for-pr" ${t.pr_rejected?'selected':''}>Not for my PR</option><option value="too-slow" ${!t.pr_rejected&&t.pr_fit==='too-slow'?'selected':''}>Too slow / downtime</option></select></label>`;}
function renderReferences(){
  const refs=state.tracks.filter(t=>t.pr_anchor||t.pr_fit==='works');
  $('#reference-status').textContent=refs.length?`${refs.length} reference or approved songs in your library. Negative feedback still excludes a song.`:'Add your PR playlist or mark a song as a PR reference to start.';
  $('#build-heavy').disabled=!refs.some(t=>!t.avoided&&!t.pr_rejected&&t.pr_fit!=='too-slow');
  $('#vary-heavy').disabled=$('#build-heavy').disabled;
  $('#reference-list').innerHTML=refs.length?refs.map(t=>`<div class="reference-row"><div><strong>${escapeHtml(t.title)}</strong><small>${escapeHtml(t.artist)}${t.pr_rejected?' · Not for PR':''}${t.pr_cue_seconds!=null?' · Your moment '+Math.floor(t.pr_cue_seconds/60)+':'+String(t.pr_cue_seconds%60).padStart(2,'0'):''}</small>${trackLink(t)}</div>${prFeedback(t)}<button class="text-button" data-reference-edit="${t.id}">Edit / PR moment ↗</button></div>`).join(''):'<p class="hint">Your songs will appear here. BPM can stay unknown.</p>';
}
document.addEventListener('click',e=>{const b=e.target.closest('[data-reference-edit]');if(b)editTrack(state.tracks.find(t=>t.id===Number(b.dataset.referenceEdit)));});
document.addEventListener('change',e=>{const el=e.target.closest('[data-taste-feedback]');if(!el)return;const previous=state.tracks.find(t=>t.id===Number(el.dataset.tasteFeedback));const old=previous?.pr_rejected?'not-for-pr':previous?.pr_fit||'unrated';action(el,async()=>{try{await api(`/api/tracks/${el.dataset.tasteFeedback}/pr-fit`,{method:'PATCH',body:JSON.stringify({pr_fit:el.value})});await refresh();notice('Saved. Your next mix will use this feedback.');}catch(err){el.value=old;throw err;}});});
$('#reference-manual').onclick=()=>{editTrack();$('#track-form').elements.pr_anchor.checked=true;};
$('#enable-reference-read').onclick=()=>{sessionStorage.setItem('tempo_reference_url',$('#reference-url').value);showSpotifyConsent('import');};
try{$('#reference-url').value=sessionStorage.getItem('tempo_reference_url')||'';}catch(e){}
$('#reference-form').onsubmit=e=>{e.preventDefault();action(e.submitter,async()=>{
  const raw=$('#reference-url').value.trim();const id=parsePlaylistId(raw);
  sessionStorage.setItem('tempo_reference_url',raw);
  if(!state.status.spotify_connected||!state.status.spotify_can_import){showSpotifyConsent('import');return;}
  $('#reference-status').textContent='Reading your playlist…';
  const result=await post('/api/spotify/reference',{playlist_id:id});await refresh();
  notice(`Set ${result.imported} songs as PR references. ${result.duplicates} duplicate entries ignored; ${result.skipped} unavailable or unsupported entries skipped.`);
});};
let heavyVariation=0;
function heavyChoices(){const f=new FormData($('#heavy-form'));return {count:Number(f.get('count')),discoveries:Number(f.get('discoveries')),strict_tempo:f.has('strict_tempo'),include_unknown:f.has('include_unknown'),allow_explicit:f.has('allow_explicit'),tested_only:f.has('tested_only'),variation:heavyVariation};}
try{const stored=JSON.parse(localStorage.getItem('tempo_heavy_choices')||'null');if(stored){for(const [k,v] of Object.entries(stored)){const el=$('#heavy-form').elements[k];if(k==='variation'){heavyVariation=Number.isInteger(v)?v:0;continue;}if(!el)continue;if(el.type==='checkbox')el.checked=!!v;else el.value=v;}}}catch(e){}
async function buildHeavy(button,vary=false){await action(button,async()=>{
  if(!$('#heavy-form').reportValidity())return;
  if(vary)heavyVariation=(heavyVariation+1)%1000001;
  const choices=heavyChoices();
  if(choices.discoveries>=choices.count)throw new Error('Choose fewer discovery slots than the total songs, leaving room for your own picks.');
  try{localStorage.setItem('tempo_heavy_choices',JSON.stringify(choices));}catch(e){}
  $('#heavy-status').textContent='Building from your picks…';
  try{const epoch=spotifyUiEpoch;const p=await post('/api/playlists/heavy-first',choices);if(epoch!==spotifyUiEpoch)return;await refresh();renderMix(p);tab('mix');$('#mix-results').scrollIntoView({block:'start'});$('#heavy-status').textContent='Your mix is ready. Review the songs before saving.';notice('Your PR mix is ready. Rate the picks to shape the next one.');}catch(err){$('#heavy-status').textContent=err.message;throw err;}
});}
$('#heavy-form').onsubmit=e=>{e.preventDefault();buildHeavy(e.submitter);};
$('#vary-heavy').onclick=e=>buildHeavy(e.currentTarget,true);
function showHeavyAttempt(p){
  prMix=p;armPrMode();setPrPlaylistLink(p);$('#pr-review-mix').hidden=false;
  $('#pr-mode-status').textContent='Choose a track and start it in Spotify. Your next logged set will be marked as a PR attempt. PR mode ends after that set.';
  $('#pr-mode-tracks').innerHTML=p.tracks.map(t=>`<div class="pr-song"><div><strong>${escapeHtml(t.title)}</strong><small>${escapeHtml(t.artist)}</small><small>${escapeHtml(t.reason)}</small>${trackLink(t)}${prFeedback(t)}</div></div>`).join('');
  tab('train');$('#pr-attempt-panel').scrollIntoView({block:'start'});
}

function parsePrCue(value){const cue=String(value||'').trim();if(!cue)return null;if(!/^[0-9]{1,3}:[0-5][0-9]$/.test(cue))throw new Error('Use minutes:seconds for your PR moment, such as 1:25.');return cue.split(':').reduce((m,v)=>m*60+Number(v),0);}

function parsePlaylistId(value){
  const raw=String(value||'').trim();let id=raw.replace(/^spotify:playlist:/,'');
  if(raw.startsWith('https://')){const u=new URL(raw);if(u.hostname!=='open.spotify.com'||u.username||u.password)throw new Error('Use a Spotify playlist link.');id=u.pathname.match(/^\/(?:intl-[a-zA-Z-]+\/)?playlist\/([A-Za-z0-9]{22})\/?$/)?.[1]||'';}
  if(!/^[A-Za-z0-9]{22}$/.test(id))throw new Error('Paste a Spotify playlist link or its 22-character ID.');return id;
}
