const $=id=>document.getElementById(id);
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const num=new Intl.NumberFormat("en-IN"),money=new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:0});
const percent=v=>(100*v).toFixed(1)+"%", time=v=>new Date(v).toLocaleString("en-IN",{day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});
const state={view:"overview",offset:0,limit:12,total:0,stream:null,busy:false,refreshing:false,again:false,accounts:[],focus:""};
const viewInfo={
 overview:["AML risk overview","Review account risk, synthetic payment activity and investigations.","Accounts requiring attention","Open an account to examine its score, graph and evidence."],
 accounts:["Account monitoring","Browse modeled account risk and review underlying activity.","Account risk register","Combined model risk is separate from the anomaly score."],
 transfers:["Transaction ledger","Monitor simulated transfers and their account-risk snapshot.","Recorded transfers","Flagging reflects the sender or receiver risk when the batch was scored."],
 cases:["Case queue","Review account alerts and maintain an analyst audit trail.","Investigation cases","Model alerts require human review. Status does not imply confirmed laundering."],
 network:["Network explorer","Investigate relationships and aggregate counterparty connections."],
 models:["Model evaluation","Compare held-out metrics across tabular, anomaly and graph models."]
};
let timer;
function toast(msg){$("toast").textContent=msg;$("toast").hidden=false;clearTimeout(timer);timer=setTimeout(()=>$("toast").hidden=true,3500)}
function error(msg){$("error").textContent=msg;$("error").hidden=false}
function riskLevel(n){return n>=80?"high":n>=65?"elevated":"low"}
function pill(n){return '<span class="pill '+riskLevel(n)+'">'+Number(n).toFixed(1)+' · '+riskLevel(n).replace(/^./,x=>x.toUpperCase())+'</span>'}
function statusPill(s){return '<span class="pill '+esc(s.toLowerCase())+'">'+esc(s)+'</span>'}
function accountBtn(id){return '<button class="account-btn" data-account="'+esc(id)+'">'+esc(id)+'</button>'}
async function api(path,options={}){
 let r=await fetch(path,{...options,headers:{"Content-Type":"application/json",...(options.headers||{})}});
 if(!r.ok){let message="HTTP "+r.status;try{let d=(await r.json()).detail;message=Array.isArray(d)?d.map(x=>x.msg).join("; "):d||message}catch{}throw new Error(message)}
 return r.json()
}
function summary(s){
 $("k-accounts").textContent=num.format(s.accounts);$("k-flagged").textContent=num.format(s.flagged_accounts);
 $("k-cases").textContent=num.format(s.active_cases);$("k-transfers").textContent=num.format(s.transfers);
 $("k-rate").textContent=(100*s.flagged_accounts/Math.max(1,s.accounts)).toFixed(1)+"% of monitored accounts";
 $("k-volume").textContent=money.format(s.volume)+" recorded";$("nav-count").textContent=s.active_cases;
 const max=Math.max(1,...s.trend.map(d=>d.total));$("activity").innerHTML=s.trend.map(d=>'<div class="activity-col" title="'+esc(d.day+": "+d.total+" total; "+d.flagged+" flagged")+'"><div class="bars"><span class="teal" style="height:'+100*d.total/max+'%"></span><span class="amber" style="height:'+100*d.flagged/max+'%"></span></div><small>'+esc(d.day.slice(5))+'</small></div>').join("");
 $("distribution").innerHTML=["Low","Elevated","High"].map(level=>{let count=s.risk_distribution.find(r=>r.level===level)?.count||0;return '<div><div class="distribution-line"><span>'+level+'</span><span>'+count+' accounts</span></div><div class="track"><b class="'+level.toLowerCase()+'" style="width:'+100*count/Math.max(1,s.accounts)+'%"></b></div></div>'}).join("");
}
function type(){return state.view==="overview"?"accounts":state.view}
function filters(){
 const t=type(),opts=t==="accounts"?[["all","All accounts"],["flagged","Flagged accounts"],["low","Low risk"]]:t==="transfers"?[["all","All transfers"],["flagged","Flagged transfers"]]:[["all","All cases"],["active","Active cases"],["Open","Open"],["Investigating","Investigating"],["Escalated","Escalated"],["Closed","Closed"]];
 $("filter").innerHTML=opts.map(([v,l])=>'<option value="'+v+'">'+l+'</option>').join("");
 $("filter").value=state.view==="overview"?"flagged":state.view==="cases"?"active":"all";
 $("search").hidden=state.view==="cases";$("search").placeholder=t==="accounts"?"Search account ID...":"Search transfer or account ID...";
}
function table(res,t){
 state.total=res.total;$("result-count").textContent=num.format(res.total)+" results";$("pagination-label").textContent=res.total?Math.min(state.offset+1,res.total)+"–"+Math.min(state.offset+state.limit,res.total)+" of "+res.total:"No matching records";
 $("prev").disabled=state.offset===0;$("next").disabled=state.offset+state.limit>=res.total;
 const heads=t==="accounts"?["Account","KYC status","Transfers (30d)","Counterparties","Risk score","Anomaly",""]:t==="transfers"?["Transfer / time","Sender","Receiver","Channel","Amount","Risk snapshot"]:["Case","Account","Risk score","Status","Opened",""];
 $("thead").innerHTML="<tr>"+heads.map(h=>"<th>"+esc(h)+"</th>").join("")+"</tr>";
 $("tbody").innerHTML=res.items.length?res.items.map(r=>{
  if(t==="accounts")return '<tr><td>'+accountBtn(r.account_id)+'<small>'+esc(r.customer_type)+'</small></td><td>'+esc(r.kyc_status)+'</td><td>'+num.format(r.inbound_count+r.outbound_count)+'</td><td>'+r.counterparties+'</td><td>'+pill(r.risk_score)+'</td><td>'+r.anomaly_score.toFixed(1)+'</td><td><button class="button small" data-account="'+esc(r.account_id)+'">Inspect ›</button></td></tr>';
  if(t==="transfers")return '<tr><td><strong>'+esc(r.tx_id)+'</strong><small>'+esc(time(r.occurred_at))+'</small></td><td>'+accountBtn(r.sender)+'</td><td>'+accountBtn(r.receiver)+'</td><td>'+esc(r.channel)+'</td><td><strong>'+money.format(r.amount)+'</strong></td><td>'+pill(r.risk_score)+'</td></tr>';
  return '<tr><td><button class="account-btn" data-case="'+esc(r.case_id)+'">'+esc(r.case_id)+'</button></td><td>'+accountBtn(r.account_id)+'</td><td>'+pill(r.current_score)+'</td><td>'+statusPill(r.status)+'</td><td>'+esc(time(r.opened_at))+'</td><td><button class="button small" data-case="'+esc(r.case_id)+'">Review ›</button></td></tr>'
 }).join(""):'<tr><td colspan="'+heads.length+'">No matching records.</td></tr>';
}
async function ledger(){
 const t=type(),p=new URLSearchParams({offset:state.offset,limit:state.limit});
 if(t==="accounts"){p.set("search",$("search").value);p.set("risk",$("filter").value)}else if(t==="transfers"){p.set("search",$("search").value);p.set("status",$("filter").value)}else p.set("status",$("filter").value);
 table(await api("/api/"+t+"?"+p),t)
}
async function loadAccounts(){
 const data=await api("/api/accounts?limit=200");state.accounts=data.items;
 let options=state.accounts.map(a=>'<option value="'+esc(a.account_id)+'">'+esc(a.account_id)+' · '+a.risk_score.toFixed(1)+'</option>').join("");
 for(const id of ["sender","receiver","network-account"]){let v=$(id).value;$(id).innerHTML=options;if(state.accounts.some(a=>a.account_id===v))$(id).value=v}
 if($("sender").value===$("receiver").value && state.accounts.length>1)$("receiver").selectedIndex=1;
 if(state.focus)$("network-account").value=state.focus;
}
function drawGraph(g){
 const canvas=$("graph"),ctx=canvas.getContext("2d"),w=canvas.width,h=canvas.height;ctx.clearRect(0,0,w,h);
 if(!g.nodes.length){ctx.fillStyle="#637886";ctx.fillText("No accounts",20,30);return}
 const positions={};let rest=g.nodes.filter(n=>n.id!==g.focus);positions[g.focus]={x:w/2,y:h/2,r:42};
 rest.forEach((n,i)=>{let a=2*Math.PI*i/Math.max(1,rest.length)-Math.PI/2;positions[n.id]={x:w/2+(w/2-110)*Math.cos(a),y:h/2+(h/2-80)*Math.sin(a),r:21}});
 for(let edge of g.edges){let a=positions[edge.sender],b=positions[edge.receiver];if(!a||!b)continue;let dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1,ux=dx/len,uy=dy/len;
 let x=b.x-ux*(b.r+4),y=b.y-uy*(b.r+4);ctx.strokeStyle="#8cb8b4";ctx.fillStyle="#8cb8b4";ctx.lineWidth=Math.min(4,1+Math.log1p(edge.count));ctx.beginPath();ctx.moveTo(a.x+ux*a.r,a.y+uy*a.r);ctx.lineTo(x,y);ctx.stroke();ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x-ux*10-uy*5,y-uy*10+ux*5);ctx.lineTo(x-ux*10+uy*5,y-uy*10-ux*5);ctx.closePath();ctx.fill()}
 for(const n of g.nodes){let p=positions[n.id];ctx.fillStyle=n.flagged?"#d58b3f":"#1b9587";ctx.strokeStyle=n.id===g.focus?"#173e42":"#fff";ctx.lineWidth=3;ctx.beginPath();ctx.arc(p.x,p.y,p.r,0,Math.PI*2);ctx.fill();ctx.stroke();ctx.fillStyle="#fff";ctx.font="bold "+(n.id===g.focus?"20":"13")+"px Segoe UI, Arial";ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(n.risk_score.toFixed(0),p.x,p.y);ctx.fillStyle="#244d51";ctx.font="13px Segoe UI, Arial";ctx.fillText(n.id,p.x,p.y+p.r+15)}
 $("graph-caption").textContent="Focus: "+g.focus+" · showing "+rest.length+" of "+g.total_neighbors+" observed counterparties.";
 $("edges").innerHTML=g.edges.length?g.edges.map(e=>'<tr><td>'+accountBtn(e.sender)+'</td><td>'+accountBtn(e.receiver)+'</td><td>'+e.count+'</td><td>'+money.format(e.amount)+'</td></tr>').join(""):'<tr><td colspan="4">No observed connections.</td></tr>';
}
async function network(){
 if(!state.accounts.length)await loadAccounts();
 const focus=$("network-account").value;const g=await api("/api/network?account_id="+encodeURIComponent(focus));state.focus=g.focus;if(g.focus)$("network-account").value=g.focus;drawGraph(g)
}
function renderModels(m){
 const pairs=[["Training accounts",m.train_accounts],["Test accounts",m.test_accounts],["Test transactions",m.test_transactions],["Test prevalence",percent(m.test_prevalence)],["Primary classifier",m.classifier],["Demo threshold",percent(m.threshold)]];
 $("model-summary").innerHTML='<h2>Independent synthetic evaluation</h2><p>Train and test networks have different account IDs and transactions.</p><div class="info-grid">'+pairs.map(([k,v])=>'<div><small>'+esc(k)+'</small>'+esc(v)+'</div>').join("")+'</div>';
 $("model-grid").innerHTML=m.metrics.map(r=>'<div class="panel"><h2>'+esc(r.name)+'</h2>'+[["Accuracy",r.accuracy],["Balanced accuracy",r.balanced_accuracy],["Precision",r.precision],["Recall",r.recall],["F1",r.f1],["Average precision / PR-AUC",r.pr_auc],["ROC-AUC",r.roc_auc]].map(([k,v])=>'<div class="stat-row"><span>'+k+'</span><strong>'+percent(v)+'</strong></div>').join("")+'<div class="matrix">'+[[r.confusion_matrix[0][0],"True negatives"],[r.confusion_matrix[0][1],"False positives"],[r.confusion_matrix[1][0],"False negatives"],[r.confusion_matrix[1][1],"True positives"]].map(([v,l])=>'<div>'+v+'<small>'+l+'</small></div>').join("")+'</div></div>').join("");
}
async function refresh(){
 if(state.refreshing){state.again=true;return}
 state.refreshing=true;
 try{summary(await api("/api/summary"));if(["overview","accounts","transfers","cases"].includes(state.view))await ledger();else if(state.view==="network")await network();else if(state.view==="models")renderModels(await api("/api/models"));$("connection-dot").className="online";$("connection").textContent="Server online";$("updated").textContent="Updated "+new Date().toLocaleTimeString("en-IN");$("error").hidden=true}
 catch(e){$("connection-dot").className="offline";$("connection").textContent="Check server";error("Unable to load data: "+e.message)}
 finally{state.refreshing=false;if(state.again){state.again=false;refresh()}}
}
function view(v){state.view=v;state.offset=0;$("search").value="";let details=viewInfo[v];$("title").textContent=details[0];$("subtitle").textContent=details[1];$("breadcrumb").textContent="WORKSPACE / "+v.toUpperCase();$("overview").hidden=v!=="overview";$("ledger").hidden=["network","models"].includes(v);$("network").hidden=v!=="network";$("models").hidden=v!=="models";document.querySelectorAll(".nav").forEach(b=>b.classList.toggle("active",b.dataset.view===v));if(!$("ledger").hidden){$("ledger-title").textContent=details[2];$("ledger-description").textContent=details[3];filters()}refresh()}
async function generate(count){if(state.busy)return;state.busy=true;$("generate").disabled=true;try{let r=await api("/api/simulate",{method:"POST",body:JSON.stringify({count})});await refresh();toast(r.created+" simulated transfer(s) recorded")}catch(e){error(e.message);stopStream()}finally{state.busy=false;$("generate").disabled=false}}
function stopStream(){clearInterval(state.stream);state.stream=null;$("stream").textContent="▶ Start stream"}
function toggleStream(){if(state.stream){stopStream();toast("Stream paused");return};$("stream").textContent="■ Pause stream";generate(1);state.stream=setInterval(()=>generate(1),5000)}
function score(label,n){return '<div class="score"><small>'+label+'</small><strong>'+Number(n).toFixed(1)+'</strong><small>/ 100</small></div>'}
async function openAccount(id){
 try{const a=await api("/api/accounts/"+encodeURIComponent(id));$("detail-title").textContent=id;
 $("detail").innerHTML='<div class="scores">'+score("Combined risk",a.risk_score)+score(a.classifier,a.classifier_score)+score("Graph model",a.graph_score)+score("Anomaly",a.anomaly_score)+'</div><div class="info-grid">'+[["KYC demo status",a.kyc_status],["Customer segment",a.customer_type],["Account age",a.age_days+" days"],["Incoming",a.inbound_count+" · "+money.format(a.inbound_value)],["Outgoing",a.outbound_count+" · "+money.format(a.outbound_value)],["Counterparties",a.counterparties]].map(([k,v])=>'<div><small>'+esc(k)+'</small>'+esc(v)+'</div>').join("")+'</div><h2>Classifier score drivers</h2><p>Reference feature replacement; positive values increase classifier score relative to a reference. Not causal or SHAP.</p>'+a.factors.map(f=>'<div class="stat-row"><span>'+esc(f.feature)+'</span><strong>'+ (f.impact>0?"+":"")+f.impact.toFixed(2)+' pp</strong></div>').join("")+
 '<div class="actions detail-actions"><button class="button" id="inspect-network">Explore network</button><button class="button" id="make-report">Generate report</button>'+(a.case?'<button class="button primary" data-case="'+esc(a.case.case_id)+'">Review case</button>':'')+'</div><div id="report-output" hidden></div><p class="case-note">The synthetic label is separate from the risk score: '+(a.synthetic_label===1?"Positive":a.synthetic_label===0?"Negative":"Unknown")+'. A model alert alone is not proof of money laundering.</p><h2 style="margin-top:14px">Recent linked transfers</h2><div class="table-scroll"><table><thead><tr><th>Transfer</th><th>From / to</th><th>Amount</th><th>Time</th></tr></thead><tbody>'+a.recent_transfers.map(t=>'<tr><td>'+esc(t.tx_id)+'</td><td>'+esc(t.sender)+' → '+esc(t.receiver)+'</td><td>'+money.format(t.amount)+'</td><td>'+esc(time(t.occurred_at))+'</td></tr>').join("")+'</tbody></table></div>';
 $("inspect-network").onclick=async()=>{state.focus=id;$("detail-dialog").close();await loadAccounts();$("network-account").value=id;view("network")};
 $("make-report").onclick=async()=>{try{let r=await api("/api/report/"+encodeURIComponent(id));let target=$("report-output");target.hidden=false;target.innerHTML='<h2>Evidence summary</h2><pre class="report">'+esc(r.report)+'</pre><button id="download-report" class="button small">Download summary</button>';$("download-report").onclick=()=>{let u=URL.createObjectURL(new Blob([r.report],{type:"text/plain"}));let link=document.createElement("a");link.href=u;link.download="AML-"+id+".txt";link.click();setTimeout(()=>URL.revokeObjectURL(u),1000)}}catch(e){toast(e.message)}};
 if(!$("detail-dialog").open)$("detail-dialog").showModal()
 }catch(e){error(e.message)}
}
async function openCase(id){
 try{let c=await api("/api/cases/"+encodeURIComponent(id));if($("detail-dialog").open)$("detail-dialog").close();$("case-title").textContent=c.case_id;
 $("case-detail").innerHTML='<div class="info-grid"><div><small>Account</small>'+accountBtn(c.account_id)+'</div><div><small>Current risk</small>'+pill(c.current_score)+'</div><div><small>Status</small>'+statusPill(c.status)+'</div></div><form id="review-form"><div class="review-fields"><label>Case status<select name="status">'+["Open","Investigating","Escalated","Closed"].map(s=>'<option'+(c.status===s?" selected":"")+'>'+s+'</option>').join("")+'</select></label><label>Analyst note<textarea maxlength="600" name="note" placeholder="Record evidence and review rationale...">'+esc(c.note)+'</textarea></label></div><p class="case-note">Case status is an analyst workflow state, not a conclusion of real crime or a formal regulatory filing.</p><div class="actions end"><button class="button primary" type="submit">Save review</button></div></form><h2 style="margin:18px 0 6px">Case history</h2>'+c.history.map(h=>'<div class="history-item"><strong>'+esc(h.status)+'</strong> <span class="muted">'+esc(time(h.occurred_at))+'</span><p>'+esc(h.note)+'</p></div>').join("");
 $("review-form").onsubmit=async e=>{e.preventDefault();let data=Object.fromEntries(new FormData(e.target));try{await api("/api/cases/"+encodeURIComponent(id),{method:"PATCH",body:JSON.stringify(data)});await refresh();await openCase(id);toast("Case review saved")}catch(e){toast(e.message)}};
 if(!$("case-dialog").open)$("case-dialog").showModal()
 }catch(e){error(e.message)}
}
document.querySelectorAll(".nav").forEach(b=>b.onclick=()=>view(b.dataset.view));
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>$(b.dataset.close).close());
document.addEventListener("click",e=>{let a=e.target.closest("[data-account]"),c=e.target.closest("[data-case]");if(a){if($("case-dialog").open)$("case-dialog").close();openAccount(a.dataset.account)}else if(c)openCase(c.dataset.case)});
$("new-transfer").onclick=async()=>{try{await loadAccounts();$("form-error").hidden=true;$("transfer-dialog").showModal()}catch(e){error(e.message)}};
$("transfer-form").onsubmit=async e=>{e.preventDefault();let d=Object.fromEntries(new FormData(e.target));d.amount=Number(d.amount);$("submit-transfer").disabled=true;try{let t=await api("/api/transfers",{method:"POST",body:JSON.stringify(d)});$("transfer-dialog").close();state.offset=0;await refresh();toast("Transfer scored: "+t.risk_score.toFixed(1)+"/100")}catch(e){$("form-error").textContent=e.message;$("form-error").hidden=false}finally{$("submit-transfer").disabled=false}};
$("generate").onclick=()=>generate(5);$("stream").onclick=toggleStream;$("export").onclick=()=>{location.href="/api/export?kind="+type()};
$("filter").onchange=()=>{state.offset=0;refresh()};let debounce;$("search").oninput=()=>{clearTimeout(debounce);debounce=setTimeout(()=>{state.offset=0;refresh()},280)};
$("prev").onclick=()=>{state.offset=Math.max(0,state.offset-state.limit);refresh()};$("next").onclick=()=>{state.offset+=state.limit;refresh()};$("network-account").onchange=()=>{state.focus=$("network-account").value;network().catch(e=>error(e.message))};
filters();refresh();setInterval(refresh,8000);
