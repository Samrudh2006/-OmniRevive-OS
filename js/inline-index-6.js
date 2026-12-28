
          (function () {
            var $=function(i){return document.getElementById(i)};
            var sec=$('recovery-demo'),cp=$('cp'),flow=$('rd-flow').children;
            var reduce=window.matchMedia&&matchMedia('(prefers-reduced-motion: reduce)').matches;
            var sv=function(p){return '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'+p+'</svg>'};
            var FAST=[
              [sv('<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>'),'Webhook Ingested',''],
              [sv('<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/>'),'HMAC Verified',''],
              [sv('<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>'),'Idempotency Lock','LOCKED'],
              [sv('<circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/>'),'AI Diagnosis','no calibrated score'],
              [sv('<polyline points="20 6 9 17 4 12"/>'),'Policy Check','ALLOWED'],
              [sv('<circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/>'),'Action Scheduled','Retry in 45m']
            ];
            var DEEP=[
              [sv('<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z"/><path d="M19 10v2a7 7 0 0 1-14 0v-2"/>'),'Voice Input',''],
              [sv('<path d="M13 2 3 14h9l-1 8 10-12h-9l1-8z"/>'),'Intent Extracted','GST Dispute'],
              [sv('<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>'),'Mutation Proposal','GSTIN Update'],
              [sv('<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10"/>'),'Cedar Gate','CFO_GATED','am'],
              [sv('<rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>'),'Mutation Held','Pending CFO Sign-off','am'],
              [sv('<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>'),'PTP Registered','Fri 11:00 AM']
            ];
            function chain(id,arr,cls){var el=$(id);arr.forEach(function(n){var d=document.createElement('div');d.className='cp-n '+(n[3]||cls);d.innerHTML='<i>'+n[0]+'</i><b>'+n[1]+'</b><span class="'+(n[3]==='am'?'am':'mut')+'">'+n[2]+'</span><span class="mut ts"></span>';el.appendChild(d)});return el.children}
            var fN=chain('ch-fast',FAST,'g'),dN=chain('ch-deep',DEEP,'pu');
            var TR=[['Webhook Received','payment.failed \u2022 pay_HDFC_9A12BC34'],['HMAC Signature Verified','Valid signature'],['Idempotency Lock Acquired','Lock held for this payment'],['AI Diagnosis Completed','GATEWAY_ERROR'],['Recovery Strategy Selected','Weibull Hazard Retry'],['Policy Engine Check','ALLOWED \u2022 within quiet-hours rule'],['Action Scheduled','Next retry at T+45m']];
            var tl=$('tl');TR.forEach(function(t){var li=document.createElement('li');li.innerHTML='<u></u><div><span class="mut tt"></span><b>'+t[0]+'</b><span class="mut">'+t[1]+'</span></div>';tl.appendChild(li)});
            var tlI=tl.children;
            var CLASS_MIX=[['TRANSIENT_GATEWAY','Bank Outage'],['INSUFFICIENT_FUNDS','Soft Declines'],['EXPIRED_MANDATE','Expired Tokens'],['ABANDONED_AUTH','Abandoned 2FA'],['SUSPICIOUS_VELOCITY','Velocity Spikes']];
            var CLASS_COLORS=['#2563eb','#f97316','#a855f7','#06b6d4','#eab308'];
            var SEG=[];
            /* The class mix is the newest benchmark run's own breakdown. With no run the
               legend names the classes and prints no share, and the ring stays empty. */
            function applyLegend(){
              var bd=(BM.ok&&window.OmniRoi&&window.OmniRoi.state)?window.OmniRoi.state.breakdown:null;
              var total=0;if(bd)CLASS_MIX.forEach(function(c){var e=bd[c[0]];if(e&&typeof e.total==='number')total+=e.total});
              var legend=$('cp-legend'),note=$('cp-legend-note');
              SEG=[];if(legend)legend.innerHTML='';
              CLASS_MIX.forEach(function(c,i){
                var e=bd?bd[c[0]]:null;
                var share=(bd&&total>0&&e&&typeof e.total==='number')?Math.round(e.total/total*100):null;
                if(legend){var s=document.createElement('span');s.textContent=share==null?c[1]:c[1]+' '+share+'%';legend.appendChild(s)}
                SEG.push([CLASS_COLORS[i],share==null?0:share]);
              });
              if(note)note.textContent=(bd&&total>0)?'Class mix from the newest benchmark run':'Class mix appears after a benchmark run; nothing measured yet';
            }
            function donut(p){var d=$('donut');if(!d)return;var tot=0;SEG.forEach(function(s){tot+=s[1]});if(!(p>0)||!SEG.length||!(tot>0)){d.style.background='';return}var acc=0,st=[];SEG.forEach(function(s){var a=acc*p/100,b=(acc+s[1])*p/100;st.push(s[0]+' '+a+'% '+b+'%');acc+=s[1]});if(p<100)st.push('#1a2740 '+p+'% 100%');d.style.background='conic-gradient('+st.join(',')+')'}
            function fmt(n){return n.toLocaleString('en-IN',{maximumFractionDigits:0})}
            function setActive(k){sec.querySelectorAll('.cp-it[data-s]').forEach(function(e){e.classList.toggle('on',e.getAttribute('data-s')===k)})}
            function setFlow(k){for(var i=0;i<flow.length;i++)flow[i].classList.toggle('on',flow[i].getAttribute('data-k')===k)}
            function clock(){return new Date().toLocaleTimeString('en-GB')}
            function reset(){[].forEach.call(fN,function(n){n.classList.remove('on');n.querySelector('.ts').textContent=''});[].forEach.call(dN,function(n){n.classList.remove('on');n.querySelector('.ts').textContent=''});
              [].forEach.call(tlI,function(l){l.classList.remove('on')});$('rec-fast').classList.remove('on');$('gate').classList.remove('on');
              setActive('ov');setFlow('');}
            function final(){reset();[].forEach.call(fN,function(n){n.classList.add('on')});[].forEach.call(dN,function(n){n.classList.add('on')});[].forEach.call(tlI,function(l){l.classList.add('on')});$('rec-fast').classList.add('on');$('gate').classList.add('on');
              bmApply(1);donut(BM.ok?100:0);setActive('ov');setFlow('ok');}
            var gen=0,running=false;
            var paused=false;
            function wait(ms,g){return new Promise(function(r){var rem=ms;(function tick(){if(g!==gen)return r(false);if(paused){setTimeout(tick,120);return}if(rem<=0)return r(true);var st=Math.min(rem,40);setTimeout(function(){rem-=st;tick()},st)})()})}
            /* Benchmark figures come from this deployment's newest benchmark run (window.OmniRoi).
               With no run every one of them renders as an em dash; nothing is filled in. */
            /* The three headline tiles read this deployment's own counters. The
               benchmark panel below them keeps the cohort's numbers, so the two are
               never mixed inside one panel. */
            var LIVE_TILES=false;
            var BM={ok:false,run:0,rate:null,txRate:null,total:null,at_risk:null,recovered:null,safety_suppressions:null,quiet_hour_deferrals:null,mean_latency_ms:null};
            function bmFmt(k,v){if(v==null)return 'n/a';
              if(k==='rate')return Number(v).toFixed(2)+'%';
              if(k==='mean_latency_ms')return Number(v).toFixed(2)+'ms';
              if(k==='total'||k==='safety_suppressions'||k==='quiet_hour_deferrals')return String(Math.round(v));
              return '\u20b9'+Number(v).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}
            /* Counts are cohort facts, not progress: they print their measured value at once.
               Only the money and the rates ramp with the animation, so the case count never
               reads as a short run while the panel is still animating. */
            var BM_COUNT_KEYS={total:1,safety_suppressions:1,quiet_hour_deferrals:1};
            /* Figures print their final value at once. They used to ramp from zero as the
               panel scrolled into view, which meant a screenshot or a quick glance could
               catch "Recovered GMV Rs 0.00" beside a 42% rate. A number that is briefly
               wrong is worse than a number that does not animate. */
            function bmApply(e){
              [].forEach.call(cp.querySelectorAll('[data-m]'),function(x){var k=x.getAttribute('data-m');var v=BM[k]==null?null:BM[k];x.textContent=BM.ok?bmFmt(k,v):'n/a'});
              var y=$('k-yield'),r=$('k-rec'),k2=$('k-risk');
              if(!LIVE_TILES){
                if(y)y.textContent=BM.ok&&BM.txRate!=null?(BM.txRate*f).toFixed(1)+'%':'n/a';
                if(r)r.textContent=BM.ok&&BM.recovered!=null?'\u20b9'+fmt(Math.floor(BM.recovered*f)):'n/a';
                if(k2)k2.textContent=BM.ok&&BM.at_risk!=null?'\u20b9'+fmt(Math.floor(BM.at_risk*f)):'n/a';
              }
              applyLegend();
              var bmT=$('cp-bm-title'),bmS=$('cp-bm-sub');
              if(bmT)bmT.textContent=(BM.ok&&BM.total!=null)?Math.round(BM.total)+'-Batch Benchmark Summary':'Benchmark Summary';
              if(bmS)bmS.textContent=(BM.ok&&BM.total!=null)?'Held-out evaluation across '+Math.round(BM.total)+' simulated Indian payment failure scenarios':'Held-out evaluation across simulated Indian payment failure scenarios; the batch size comes from the newest run';
              if(BM.ok)donut(f>=1?100:Math.round(f*100));}
            function bmLoad(){if(!window.OmniRoi){setTimeout(bmLoad,200);return}
              window.OmniRoi.onReady(function(st){
                BM.ok=!!(st.runCount>0&&st.rate!=null);BM.run=st.runCount;BM.rate=st.rate;BM.txRate=st.txRate;BM.total=st.total;
                BM.at_risk=st.atRisk;BM.recovered=st.recovered;BM.safety_suppressions=st.safetySuppressions;
                BM.quiet_hour_deferrals=st.quietHourDeferrals;BM.mean_latency_ms=st.latency;
                var sim=sec.querySelector('.cp-sim');
                if(sim)sim.textContent=BM.ok?('Benchmark figures from the newest run ('+BM.run+'); other values are examples'):'No benchmark run in this deployment: benchmark figures show as n/a';
                var note=document.querySelector('.rd-note');
                if(note)note.textContent=BM.ok?('Sample data. Benchmark figures come from the newest benchmark run ('+BM.run+'), whose cohort is generated by the runner rather than real merchant traffic.'):'Sample data. No benchmark has run in this deployment, so benchmark figures show as n/a.';
                /* The three headline tiles read this deployment's own counters, not the
                   cohort. A cohort figure sitting where a visitor reads it as traffic is
                   exactly the confusion this project is removing. */
                fetch('https://omnirevive-os.onrender.com/api/v1/dashboard/summary',{headers:{'Accept':'application/json'}})
                  .then(function(r){return r.ok?r.json():null})
                  .then(function(j){
                    var k=j&&j.data&&j.data.kpis;
                    if(!k)return;
                    LIVE_TILES=true;
                    var y=$('k-yield'),r=$('k-rec'),k2=$('k-risk');
                    var rate=k.net_confirmed_recovery_rate_pct;
                    if(y)y.textContent=(rate==null)?'n/a':Number(rate).toFixed(1)+'%';
                    if(r)r.textContent='\u20b9'+fmt(Math.floor(k.payment_confirmed_recovered_gmv_inr||0));
                    if(k2)k2.textContent='\u20b9'+fmt(Math.floor(k.at_risk_gmv_inr||0));
                  })
                  .catch(function(){ /* leave the tiles on the cohort values, which their label names */ });
                bmApply(1);});
            }
            function setAll(e){bmApply(e);donut(Math.round(100*e))}
            async function count(g,ms){var t0=performance.now();setAll(0);while(true){var p=Math.min(1,(performance.now()-t0)/ms),e=1-Math.pow(1-p,3);setAll(e);
              if(p>=1)break;if(!(await wait(32,g)))return false}return true}
            async function play(g){
              while(g===gen){
                reset();setFlow('fail');setActive('fast');
                if(!(await count(g,1800)))return;
                if(!(await wait(300,g)))return;
                setFlow('run');
                for(var i=0;i<6;i++){fN[i].classList.add('on');fN[i].querySelector('.ts').textContent=clock();
                  if(i<TR.length){var li=tlI[i];li.querySelector('.tt').textContent=clock();li.classList.add('on')}
                  if(!(await wait(650,g)))return}
                tlI[6].querySelector('.tt').textContent=clock();tlI[6].classList.add('on');$('rec-fast').classList.add('on');setFlow('ok');
                if(!(await wait(900,g)))return;
                setActive('deep');
                for(var j=0;j<6;j++){dN[j].classList.add('on');dN[j].querySelector('.ts').textContent=clock();if(!(await wait(600,g)))return}
                $('gate').classList.add('on');
                if(!(await wait(700,g)))return;
                setActive('bm');setFlow('ok');
                
                if(!(await wait(3000,g)))return;
                if(tourOn&&!manual){tourTok++;runTour(0,tourTok);return}
              }
            }
            function start(){if(hold)return;if(running){paused=false;return}running=true;paused=false;gen++;play(gen)}
            function pause(){paused=true}
            function stop(){running=false;paused=false;gen++}
            /* sidebar views: simulated, labelled sample data only */
            var B=function(a){return a};
            var DIST=[['Bank Outage',35,'#2563eb'],['Soft Declines',25,'#f97316'],['Expired Tokens',20,'#a855f7'],['Velocity Spikes',10,'#06b6d4'],['Abandoned 2FA',10,'#eab308']];
            var VIEWS={
            'Fast Loop (B2C)':{t:'Fast-Loop: Ingestion & Recovery Engine',s:'Real-time handling of failed payments & subscription mandates',k:[['Scenario','HDFC Timeout 504','Sample scenario'],['Amount','\u20b92,499','Sample payment'],['Retry window','T+45m','Weibull hazard retry'],['Model confidence','not measured','No calibrated score']],
              c:['Stage','Detail','Result'],r:[['Webhook Ingested','payment.failed \u2022 pay_HDFC_9A12BC34','OK|g'],['HMAC Signature Verified','Valid signature','OK|g'],['Idempotency Lock','Lock held for this payment','LOCKED|bl'],['AI Diagnosis','GATEWAY_ERROR','OK|g'],['Policy Check','Within quiet-hours rule','ALLOWED|g'],['Action Scheduled','Retry in T+45m','SCHEDULED|am']],
              side:['bars','Failure types in the 100-case sample',DIST]},
            'Deep Loop (Voice)':{t:'Deep-Loop: B2B Voice & PTP Engine',s:'Autonomous conversational recovery for high-value invoices',k:[['Invoice','inv_enterprise_998','Sample invoice'],['Value','\u20b985,000','Sample'],['Customer','Sample Merchant Pvt Ltd','Sample customer'],['Gate','APPROVAL_GATED','Pending CFO sign-off']],
              c:['Stage','Detail','Result'],r:[['Voice Input','Telugu / Hindi / English objection','HEARD|g'],['Intent Extracted','GST Dispute','OK|g'],['Mutation Proposal','GSTIN Update','PROPOSED|bl'],['Cedar Gate','Invoice above \u20b950,000 gated','CFO_GATED|am'],['Mutation Held','Pending CFO sign-off','GATED|am'],['PTP Registered','Fri 11:00 AM','PENDING|mut']],
              side:['kv','Financial Governance Gate',[['Rule','Invoices \u2265 \u20b950,000 need CFO sign-off before tax ledger mutation'],['Status','APPROVAL_GATED'],['Mode','Simulated']]]},
            'Bulk Batch CSV':{t:'Bulk Batch CSV',s:'Run many failed payments through the engines in one upload',k:[['Batch size','100','Simulated cases'],['Format','CSV','payment_id, amount, error'],['Mode','Dry run','Simulated'],['Status','Sample','No real upload']],
              c:['Case','Scenario','Amount','Planned action'],r:[['case_001','HDFC bank timeout 504','\u20b92,499','Weibull retry|g'],['case_002','UPI U16 risk decline','\u20b9799','Cool-off retry|g'],['case_003','Card token expired','\u20b91,299','Token refresh|bl'],['case_004','Velocity spike','\u20b9499','Throttle & retry|am'],['case_005','Abandoned 2FA','\u20b9999','Nudge on WhatsApp|pu'],['case_006','GST invoice dispute','\u20b985,000','CFO gate|am']],
              side:['bars','Scenario mix',DIST]},
            'Financial Yield & ROI':{t:'Financial Yield & ROI',s:'Figures from the newest benchmark run in this deployment',bm:true,k:[],c:['Metric','Value'],r:[],side:['kv','Where these come from',[['Source','POST /api/v1/benchmark/run'],['Cohort','Generated by the runner, not real traffic'],['Empty','Shown as n/a until a run exists']]]},
            'NPCI Switch Radar':{t:'NPCI Switch Radar',s:'Rail-level signals that feed the diagnosis step',k:[['Rails watched','UPI, IMPS, Cards','Sample'],['Signal source','Simulated','No live NPCI feed'],['Sample code','UPI U16','Risk-control decline'],['Mode','Simulated','Simulated']],
              c:['Rail / code','Sample signal','Engine handling'],r:[['UPI U16','Risk-control decline','Cool-off retry|g'],['HDFC 504','Bank timeout','Weibull hazard retry|g'],['Card network','Soft decline','Retry after window|bl'],['Issuer outage','Bank outage pattern','Defer & re-route|am']],
              side:['bars','Bank Outage vs other causes (100-case sample)',DIST]},
            'Card Token Lifecycle':{t:'Card Token Lifecycle',s:'Detect expiring or expired tokens before they fail',k:[['Tracked states','4','Active, Expiring, Expired, Refreshed'],['Expired Tokens','20%','Of 100-case sample'],['Action','Token refresh','Simulated'],['Mode','Simulated','No real cards']],
              c:['Token (sample)','State','Planned action'],r:[['tok_sample_01','Active','Monitor|g'],['tok_sample_02','Expiring','Request refresh|am'],['tok_sample_03','Expired','Token refresh|bl'],['tok_sample_04','Refreshed','Retry payment|g']],
              side:['bars','Share of failures from expired tokens',[['Expired Tokens',20,'#a855f7'],['Other causes',80,'#33465c']]]},
            'PTP Scheduling Matrix':{t:'PTP Scheduling Matrix',s:'Promise-to-pay slots registered by the voice loop',k:[['Sample slot','Fri 11:00 AM','From Deep-Loop sample'],['Quiet hours','TRAI rule','Respected'],['Clamp','10%','Policy engine'],['Mode','Simulated','Simulated']],
              c:['Invoice','Customer','Promise slot','Status'],r:[['inv_enterprise_998','Sample Merchant Pvt Ltd','Fri 11:00 AM','Pending CFO sign-off|am'],['inv_sample_02','Sample customer','Mon 10:30 AM','Scheduled|g'],['inv_sample_03','Sample customer','Tue 04:00 PM','Scheduled|g']],
              side:['kv','Scheduling rules',[['Quiet hours','TRAI quiet-hours rule enforced'],['Window','Within allowed call hours only'],['Gate','\u2265 \u20b950,000 needs CFO sign-off']]]},
            'Policy Guardrails':{t:'Policy Guardrails',s:'Cedar policy checks that run before any action',k:[['Policy engine','Cedar','cedarpy Rust'],['Rules loaded','7','5 permit, 2 forbid'],['Max attempts','3','Per payment'],['Mode','Simulated','Simulated']],
              c:['Guardrail','What it does','Result'],r:[['TRAI quiet hours','Blocks contact outside allowed hours','ALLOWED|g'],['10% clamp','Caps adjustment per action','ALLOWED|g'],['Max attempts 3/3','Stops endless retries','ALLOWED|g'],['Idempotency lock','No double charge on one payment','LOCKED|bl'],['CFO sign-off \u2265 \u20b950,000','Holds tax-ledger mutations','GATED|am']],
              side:['kv','Policy result',[['Last decision','ALLOWED'],['Reason','Within quiet-hours rule + 10% clamp'],['Source','cedarpy Rust evaluator']]]},
            'Red-Team Attack Lab':{t:'Red-Team Attack Lab',s:'Simulated attacks against the recovery engines',k:[['Attacks shown','5','Simulated'],['Blocked','5','In this sample'],['Mode','Simulated','No real systems'],['Status','Simulated','No live systems']],
              c:['Simulated attack','Defence','Result'],r:[['Replay the same webhook','Idempotency lock','BLOCKED|rd'],['Forged webhook signature','HMAC verification','REJECTED|rd'],['Prompt injection in voice objection','Intent allow-list','IGNORED|rd'],['Retry beyond limit','Max attempts 3/3','BLOCKED|rd'],['Skip CFO sign-off','Governance gate','GATED|am']],
              side:['kv','Note',[['Scope','Sample scenarios only'],['Data','No real customer data'],['Mode','Simulated']]]},
            'Immutable Audit Ledger':{t:'Immutable Audit Ledger',s:'Append-only record of every decision',k:[['Entries shown','6','Sample trace'],['Ledger type','Append-only','Hash-chained'],['Trace','tr_sample','Simulated trace'],['Mode','Simulated','Simulated']],
              c:['#','Event','Hash (sample)'],r:[['1','Webhook Received','9f3a\u20261c|mut'],['2','HMAC Signature Verified','b71d\u20260e|mut'],['3','Idempotency Lock Acquired','4c02\u2026a9|mut'],['4','AI Diagnosis Completed','e5a8\u202677|mut'],['5','Recovery Strategy Selected','12bf\u202665|mut'],['6','Action Scheduled','a0d4\u2026f3|mut']],
              side:['kv','Why it matters',[['Tamper-evident','Each entry links to the one before'],['Replayable','Any decision can be re-checked'],['Hashes','Sample values, not real']]]},
            '100-Case Benchmark':{t:'100-Case Benchmark',s:'The newest held-out cohort generated by the benchmark runner',bm:true,k:[],c:['Metric','Value'],r:[],side:['bars','Failure Type Distribution (100 calibrated cases)',DIST]},
            'AI Evaluation Suite':{t:'AI Evaluation Suite',s:'Ragas-style checks on the diagnosis and voice answers',k:[['Framework','Ragas','Planned checks'],['Measured now','None','Not run in this deployment'],['Model','diagnostic-ensemble-v2.1','Sample label'],['Mode','Simulated','Simulated']],
              c:['Check','Value','Status'],r:[['Faithfulness','n/a','Not measured|mut'],['Answer relevancy','n/a','Not measured|mut'],['Context precision','n/a','Not measured|mut'],['Policy adherence','0 violations (simulated)','Sample|g']],
              side:['kv','Honest note',[['Scores','Not published until measured'],['Source','Nothing invented for this deployment']]]},
            'Weibull Analytics':{t:'Weibull Analytics',s:'Hazard-based retry timing',k:[['Strategy','WEIBULL_HAZARD_RETRY','Sample strategy'],['Retry window','T+45m','Sample'],['Max attempts','3 / 3','Policy'],['Curve','Illustrative','Not real data']],
              c:['Attempt','Timing','Reason'],r:[['1','T+45m','Peak recovery window|g'],['2','Next allowed window','Respect quiet hours|bl'],['3','Final window','Max attempts reached|am']],
              side:['curve','Illustrative hazard curve (not measured data)']},
            'Control Plane Config':{t:'Control Plane Config',s:'Settings this deployment runs with',k:[['Mode','Simulated','Simulated rail signals'],['Policy engine','Cedar','cedarpy Rust'],['Max attempts','3','Per payment'],['CFO gate','\u2265 \u20b950,000','Sample rule']],
              c:['Setting','Value'],r:[['Simulation mode','on'],['Quiet hours','TRAI rule'],['Adjustment clamp','10%'],['CFO sign-off threshold','\u20b950,000'],['Diagnostic model','diagnostic-ensemble-v2.1']],
              side:['kv','Read-only in this deployment',[['Edit','Disabled in simulated mode'],['Live systems','Not connected']]]},
            'Structured Event Logs':{t:'Structured Event Logs',s:'Machine-readable events behind the Decision Trace',k:[['Format','JSON lines','Sample'],['Trace','tr_sample','Simulated'],['Events','6','This run'],['Mode','Simulated','Simulated']],
              c:['Level','Event','Fields'],r:[['INFO','webhook.received','payment=pay_HDFC_9A12BC34|g'],['INFO','signature.verified','valid=true|g'],['INFO','idempotency.locked','key=merchant_123:pay_9A12BC34|bl'],['INFO','diagnosis.completed','class=TRANSIENT_GATEWAY conf=0.95|g'],['INFO','policy.checked','result=ALLOWED|g'],['INFO','action.scheduled','retry=T+45m|am']],
              side:['kv','Log notes',[['Source','Sample events from the sample trace'],['Customer data','None']]]},
            'Security & SRE Alerts':{t:'Security & SRE Alerts',s:'Open items needing attention (sample)',k:[['Open alerts','2','Simulated'],['Critical','0','None in sample'],['Mode','Simulated','Simulated'],['Source','Sample','No live monitoring']],
              c:['Severity','Alert','State'],r:[['Medium','Replay attempt blocked by idempotency lock','BLOCKED|bl'],['Medium','CFO sign-off pending on inv_enterprise_998','OPEN|am']],
              side:['kv','Note',[['Alerts','Sample alerts, not live incidents']]]},
            'Playbook & Video Docs':{t:'Playbook & Video Docs',s:'Runbooks for the two recovery loops',k:[['Runbooks','4','Titles only'],['Videos','None','Not embedded'],['Status','Sample','Simulated'],['Mode','Simulated','Simulated']],
              c:['Playbook','Covers'],r:[['Failed-payment recovery','Fast-Loop stages and retry rules'],['GST invoice dispute','Voice loop and CFO sign-off'],['Quiet hours & clamps','Policy guardrails'],['Incident response','Alerts and audit ledger']],
              side:['kv','About these docs',[['Content','Short outlines for this deployment'],['Links','Not connected in simulated mode']]]}
            };
            /* auto tour: runs through the views by itself; any click pauses it, resumes after 12s idle */
            var ORDER=['Fast Loop (B2C)','Deep Loop (Voice)','Bulk Batch CSV','Financial Yield & ROI','NPCI Switch Radar','Card Token Lifecycle','PTP Scheduling Matrix','Policy Guardrails','Red-Team Attack Lab','Immutable Audit Ledger','100-Case Benchmark','AI Evaluation Suite','Weibull Analytics','Control Plane Config','Structured Event Logs','Security & SRE Alerts','Playbook & Video Docs'];
            var tourTok=0,idleT=null,cur='Overview',itemOf={},manual=false,tourOn=!reduce;
            function tw(ms,t){return new Promise(function(r){var rem=ms;(function tick(){if(t!==tourTok)return r(false);if(paused){setTimeout(tick,150);return}if(rem<=0)return r(true);var st=Math.min(rem,50);setTimeout(function(){rem-=st;tick()},st)})()})}
            async function runTour(from,t){
              for(var i=from;i<ORDER.length;i++){if(t!==tourTok)return;var lb=ORDER[i];cur=lb;showView(lb,itemOf[lb]);if(!(await tw(1500,t)))return;
                var rg=vEl.querySelector('input[type=range]');
                if(rg){for(var k=0;k<=20;k++){rg.value=45+Math.round(k*2.25/5)*5;rg.dispatchEvent(new Event('input'));if(!(await tw(70,t)))return}for(k=20;k>=9;k--){rg.value=45+Math.round(k*2.25/5)*5;rg.dispatchEvent(new Event('input'));if(!(await tw(70,t)))return}if(!(await tw(1500,t)))return;continue}
                var bs=[].slice.call(vEl.querySelectorAll('.cpv-btn')).filter(function(b){return !/Pause|Replay|Re-run|disabling/.test(b.textContent)});
                if(!bs.length){if(!(await tw(lb==='Structured Event Logs'?6500:3800,t)))return;continue}
                for(var j=0;j<bs.length;j++){if(t!==tourTok)return;if(!bs[j].disabled)bs[j].click();if(!(await tw(j===0&&bs.length>1?4300:(bs.length===1?4300:2600),t)))return}
                if(!(await tw(1000,t)))return}
              if(t===tourTok){cur='Overview';showView('Overview',itemOf['Overview'])}}
            var vEl=$('cp-view'),bodyEl=sec.querySelector('.cp-body:not(.cp-view)'),hold=false;
            function esc(x){return String(x).replace(/&/g,'&amp;').replace(/</g,'&lt;')}
            function cell(v){var p=String(v).split('|');return p[1]?'<span class="'+p[1]+'">'+esc(p[0])+'</span>':esc(p[0])}
            function sideHtml(sd){var h='<div class="cp-card cpv-a" style="--i:5"><h4>'+esc(sd[1])+'</h4>';
              if(sd[0]==='bars'){sd[2].forEach(function(b){h+='<div class="cpv-bar"><span>'+esc(b[0])+'</span><div><i data-w="'+b[1]+'" style="background:'+b[2]+'"></i></div><em>'+b[1]+'%</em></div>'})}
              else if(sd[0]==='kv'){sd[2].forEach(function(x){h+='<div class="cpv-kv"><span class="mut">'+esc(x[0])+'</span><b>'+esc(x[1])+'</b></div>'})}
              else{h+='<svg viewBox="0 0 300 130" class="cpv-svg"><path d="M10 120 H290 M10 10 V120" stroke="#1a2740" fill="none"/><path class="cpv-curve" d="M10 110 C60 100 90 30 140 28 C190 26 220 80 290 60" fill="none" stroke="#38bdf8" stroke-width="2.5" pathLength="1"/><circle class="cpv-dot" cx="140" cy="28" r="4" fill="#fbbf24"/><text x="146" y="22" fill="#93a3ba" font-size="9">T+45m</text></svg>'}
              return h+'</div>'}
            var NUM=/(?<![A-Za-z_\d.:+\u2026])\d[\d,]*(?:\.\d+)?(?![A-Za-z_\d:\u2026])/g;
            function animNums(root){if(reduce)return;var nodes=[];[].forEach.call(root.querySelectorAll('.cpv-k strong,.cpv-t td,.cpv-bar em,.cpv-kv b'),function(el){var w=document.createTreeWalker(el,NodeFilter.SHOW_TEXT,null);var n;while((n=w.nextNode())){NUM.lastIndex=0;if(NUM.test(n.nodeValue))nodes.push([n,n.nodeValue])}});
              if(!nodes.length)return;var t0=performance.now(),D=1300;
              (function step(){var p=Math.min(1,(performance.now()-t0)/D),e=1-Math.pow(1-p,3);
                nodes.forEach(function(x){if(!x[0].parentNode)return;x[0].nodeValue=x[1].replace(NUM,function(m){var d=(m.split('.')[1]||'').length,v=parseFloat(m.replace(/,/g,''))*e;return m.indexOf(',')>-1?v.toLocaleString('en-IN',{minimumFractionDigits:d,maximumFractionDigits:d}):v.toFixed(d)})});
                if(p<1&&!vEl.hidden)requestAnimationFrame(step);else nodes.forEach(function(x){if(x[0].parentNode)x[0].nodeValue=x[1]})})()}
            /* light interactions per view: vanilla JS, simulated only */
            var sl=function(ms){return new Promise(function(r){setTimeout(r,ms)})};
            var STAT={'OK':'g','LOCKED':'bl','ALLOWED':'g','SCHEDULED':'am','HEARD':'g','PROPOSED':'bl','GATED':'am','PENDING':'mut','BLOCKED':'rd','REJECTED':'rd','IGNORED':'rd'};
            function mkAPI(root,tok){var A={root:root,
              rows:function(){return [].slice.call(root.querySelectorAll('tbody tr:not(.cpv-x)'))},
              set:function(tr,i,t){tr.cells[i].innerHTML=cell(t)},
              hot:function(tr){[].forEach.call(root.querySelectorAll('tbody tr.hot'),function(r){r.classList.remove('hot')});if(tr)tr.classList.add('hot')},
              live:function(){return tok===vEl._tok&&!vEl.hidden},
              toast:function(m,c){var t=root.querySelector('.cpv-toast');t.className='cpv-toast on '+(c||'g');t.textContent=m;clearTimeout(t._h);t._h=setTimeout(function(){t.classList.remove('on')},4200)},
              btn:function(l,fn,sec){var b=document.createElement('button');b.type='button';b.className='cpv-btn'+(sec?' sec':'');b.textContent=l;b.onclick=function(){if(b.disabled)return;b.disabled=true;Promise.resolve(fn(b)).then(function(){b.disabled=false},function(){b.disabled=false})};root.querySelector('.cpv-acts').insertBefore(b,root.querySelector('.cpv-toast'));return b},
              seq:async function(list,fn,ms){for(var i=0;i<list.length;i++){await sl(ms);if(!A.live())return false;fn(list[i],i)}return true},
              add:function(cells,top){var tb=root.querySelector('tbody'),tr=document.createElement('tr');tr.className='cpv-new hot';tr.innerHTML=cells.map(function(c){return '<td>'+cell(c)+'</td>'}).join('');top?tb.insertBefore(tr,tb.firstChild):tb.appendChild(tr);return tr},
              kpi:function(i,t){var e=root.querySelectorAll('.cpv-k strong')[i];if(e)e.textContent=t}};return A}
            function runSteps(A,col,res,ms,pre,done,dc){var rows=A.rows();rows.forEach(function(r){A.set(r,col,pre||'queued|mut')});
              return A.seq(rows,function(tr,i){A.hot(tr);A.set(tr,col,res[i])},ms).then(function(ok){A.hot(null);if(ok)A.toast(done,dc)})}
            var HOOK={
            'Fast Loop (B2C)':function(A){A.btn('Ingest sample webhook',function(){return runSteps(A,2,['OK|g','OK|g','LOCKED|bl','OK|g','ALLOWED|g','SCHEDULED|am'],620,'waiting|mut','Done: retry scheduled at T+45m (simulated)')})},
            'Deep Loop (Voice)':function(A){var run=A.btn('Run voice turn',function(){return runSteps(A,2,['HEARD|g','OK|g','PROPOSED|bl','CFO_GATED|am','GATED|am','PENDING|mut'],620,'waiting|mut','Mutation held for CFO sign-off (simulated)','am')});
              A.btn('CFO approve (sim)',function(){var r=A.rows();A.set(r[4],2,'APPROVED|g');A.set(r[5],2,'REGISTERED|g');A.kpi(3,'APPROVED');A.hot(r[4]);A.toast('Approved in this run: PTP registered Fri 11:00 AM (simulated)')},true)},
            'Bulk Batch CSV':function(A){A.btn('Run dry batch',function(){var r=A.rows(),o=r.map(function(x){return x.cells[3].textContent});A.kpi(3,'Running');
              return A.seq(r,function(tr,i){A.hot(tr);A.set(tr,3,'running...|bl')},0).then(function(){return A.seq(r,function(tr,i){A.set(tr,3,o[i]+' (done)|g')},450)}).then(function(ok){A.hot(null);if(ok){A.kpi(3,'Done');A.toast('6 of 6 processed. Dry run, nothing sent.')}})})},
            'Financial Yield & ROI':function(A){A.btn('Replay 100-case run',function(){renderView('Financial Yield & ROI')})},
            '100-Case Benchmark':function(A){A.btn('Re-run benchmark',function(){renderView('100-Case Benchmark')})},
            'NPCI Switch Radar':function(A){var P=[['Issuer 5xx','Bank outage pattern','Defer & re-route|am'],['UPI U30','Beneficiary bank slow','Backoff retry|g'],['3DS failure','Auth challenge failed','Offer alternate rail|bl'],['UPI U16','Risk-control decline','Cool-off retry|g']],n=0;
              A.btn('Inject sample signal',function(){var p=P[n++%P.length];A.hot(null);A.add(p,true);A.toast('Signal "'+p[0]+'" diagnosed and routed (simulated)')})},
            'Card Token Lifecycle':function(A){var ST=['Active','Expiring','Expired','Refreshed'],AC={'Active':'Monitor|g','Expiring':'Request refresh|am','Expired':'Token refresh|bl','Refreshed':'Retry payment|g'},CL={'Active':'g','Expiring':'am','Expired':'rd','Refreshed':'bl'};
              A.btn('Advance lifecycle',function(){var r=A.rows();return A.seq(r,function(tr){var s=ST[(ST.indexOf(tr.cells[1].textContent.trim())+1)%4];A.hot(tr);A.set(tr,1,s+'|'+CL[s]);A.set(tr,2,AC[s])},380).then(function(ok){A.hot(null);if(ok)A.toast('Each sample token moved one step (simulated)')})})},
            'PTP Scheduling Matrix':function(A){var S=['Wed 03:30 PM','Thu 11:15 AM','Fri 05:00 PM'],n=0;
              A.btn('Register promise',function(){var k=A.rows().length+1;A.hot(null);A.add(['inv_sample_0'+k,'Sample customer',S[n++%3],'Scheduled|g']);A.toast('Promise registered inside allowed call hours (simulated)')})},
            'Policy Guardrails':function(A){A.btn('Test sample action',function(){return runSteps(A,2,['ALLOWED|g','ALLOWED|g','ALLOWED|g','LOCKED|bl','GATED|am'],560,'queued|mut','Action allowed with 1 gate: CFO sign-off (simulated)','am')})},
            'Red-Team Attack Lab':function(A){A.btn('Launch attacks',function(){return runSteps(A,2,['BLOCKED|rd','REJECTED|rd','IGNORED|rd','BLOCKED|rd','GATED|am'],560,'attacking...|mut','All 5 stopped by guardrails (simulated)')})},
            'Immutable Audit Ledger':function(A){A.btn('Append entry',function(){var n=A.rows().length+1,h=Math.random().toString(16).slice(2,6)+'\u2026'+Math.random().toString(16).slice(2,4);A.hot(null);A.add([String(n),['Retry Executed (sample)','Payment Recovered (sample)','Decision Logged (sample)'][n%3],h+'|mut']);A.kpi(0,String(n));A.toast('Entry '+n+' appended, linked to entry '+(n-1)+' (sample hash)')})},
            'AI Evaluation Suite':function(A){A.btn('Run eval',function(){var r=A.rows();return A.seq(r,function(tr){A.hot(tr)},380).then(function(){A.hot(null);A.toast('Not run: no scores are shown until they are measured','am')})})},
            'Weibull Analytics':function(A){var w=document.createElement('label');w.className='cpv-rng';w.innerHTML='<span>Retry at <b>T+45m</b></span><input type="range" min="15" max="120" step="5" value="45">';var root=A.root;root.querySelector('.cpv-acts').insertBefore(w,root.querySelector('.cpv-toast'));
              var inp=w.querySelector('input'),pa=root.querySelector('.cpv-curve'),dot=root.querySelector('.cpv-dot'),tx=root.querySelector('.cpv-svg text');
              inp.oninput=function(){var m=+inp.value,f=(m-15)/105,pt=pa.getPointAtLength(f*pa.getTotalLength());dot.setAttribute('cx',pt.x);dot.setAttribute('cy',pt.y);tx.setAttribute('x',Math.min(pt.x+6,262));tx.setAttribute('y',pt.y-7);tx.textContent='T+'+m+'m';w.querySelector('b').textContent='T+'+m+'m';A.kpi(1,'T+'+m+'m');var r=A.rows();r[0].cells[1].textContent='T+'+m+'m'}},
            'Control Plane Config':function(A){var c=0;A.btn('Clamp 10% / 5%',function(){var r=A.rows();c^=1;r[2].cells[1].textContent=c?'5%':'10%';A.hot(r[2]);A.toast('Clamp set to '+(c?'5%':'10%')+' in the simulation only')});
              A.btn('Try disabling simulation mode',function(){var r=A.rows();A.hot(r[0]);r[0].classList.add('shake');setTimeout(function(){r[0].classList.remove('shake')},500);A.toast('Locked on: simulation mode cannot be turned off here','am')},true)},
            'Structured Event Logs':function(A){var P=[['INFO','retry.executed','attempt=1 window=T+45m|g'],['INFO','payment.recovered','amount=2499 sim=true|g'],['WARN','quiet_hours.deferred','next_window=09:00|am'],['INFO','audit.appended','entry=sample|bl'],['INFO','webhook.received','payment=pay_HDFC_9A12BC34|g']],n=0,on=true;
              var b=A.btn('Pause stream',function(){on=!on;b.textContent=on?'Pause stream':'Resume stream'},true);
              vEl._iv=setInterval(function(){if(!A.live()){clearInterval(vEl._iv);return}if(!on)return;var tb=vEl.querySelector('tbody');var p=P[n++%P.length];A.add([p[0],p[1],p[2]],false);A.hot(tb.lastChild);while(tb.rows.length>9)tb.deleteRow(0)},1400)},
            'Security & SRE Alerts':function(A){A.btn('Acknowledge next',function(){var r=A.rows().filter(function(x){return /OPEN|BLOCKED/.test(x.cells[2].textContent)});if(!r.length){A.toast('Nothing left to acknowledge','am');return}A.set(r[0],2,'ACKNOWLEDGED|g');A.hot(r[0]);var bd=document.querySelector('#cp .cp-tg[data-al]');var left=A.rows().filter(function(x){return !/ACK/.test(x.cells[2].textContent)}).length;A.kpi(0,String(left));if(bd){bd.textContent=left;bd.style.display=left?'':'none'}A.toast('Acknowledged (simulated). '+left+' open.')})},
            'Playbook & Video Docs':function(A){var D={'Failed-payment recovery':'1 Ingest the failed payment. 2 Verify signature. 3 Lock idempotency. 4 Diagnose. 5 Check policy. 6 Schedule the retry.','GST invoice dispute':'1 Capture the objection. 2 Extract intent. 3 Propose the GSTIN update. 4 Hold for CFO sign-off. 5 Register the promise to pay.','Quiet hours & clamps':'Contact only in allowed hours. Cap any adjustment at the clamp. Defer to the next window.','Incident response':'Check alerts. Confirm the audit ledger entry. Acknowledge. Review the decision trace.'};
              function tog(tr){var nx=tr.nextSibling;if(nx&&nx.classList.contains('cpv-x')){nx.remove();return}var x=document.createElement('tr');x.className='cpv-x';x.innerHTML='<td colspan="2" class="mut">'+esc(D[tr.cells[0].textContent])+' (outline only)</td>';tr.parentNode.insertBefore(x,tr.nextSibling)}
              A.rows().forEach(function(tr){tr.style.cursor='pointer';tr.onclick=function(){tog(tr)}});A.btn('Expand all',function(){A.rows().forEach(function(tr){var nx=tr.nextSibling;if(!(nx&&nx.classList.contains('cpv-x')))tog(tr)})})}
            };
            function benchView(v){if(!v.bm)return v;
              var o={t:v.t,s:v.s,bm:true,c:v.c,side:v.side};
              function inr(n){return '\u20b9'+Number(n).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2})}
              if(!BM.ok){o.s='No benchmark has run in this deployment, so this panel has nothing to report';
                o.k=[['Recovery rate','n/a','needs a run'],['Recovered GMV','n/a','needs a run'],['At-risk GMV','n/a','needs a run'],['Transactions','n/a','needs a run']];
                o.r=[['Total At-Risk GMV','n/a'],['Recovered GMV','n/a'],['Safety Suppressions','n/a'],['Mean Processing Latency','n/a']];
                o.side=['kv','How this fills in',[['Run','POST /api/v1/benchmark/run'],['Then','This panel reports that run'],['Cohort','Generated by the runner, not real traffic']]];
                return o}
              o.s='Figures from the newest benchmark run in this deployment';
              o.k=[['Tx Recovery Rate',(BM.txRate==null?'n/a':BM.txRate.toFixed(1)+'%'),'run '+BM.run],['Recovered GMV',inr(BM.recovered),'measured'],['At-Risk GMV',inr(BM.at_risk),'measured'],['Net GMV Recovery',BM.rate.toFixed(2)+'%','run '+BM.run]];
              o.r=[['Total Transactions',String(Math.round(BM.total))],['Recovered GMV',inr(BM.recovered)+'|g'],['Safety Suppressions',String(Math.round(BM.safety_suppressions))],['Quiet-Hour Deferrals',String(Math.round(BM.quiet_hour_deferrals))],['Mean Processing Latency',BM.mean_latency_ms.toFixed(2)+'ms|bl']];
              return o}
            function renderView(label){var v=VIEWS[label];if(!v)return;v=benchView(v);
              var h='<div class="cpv-head cpv-a" style="--i:0"><div><h3>'+esc(v.t)+'</h3><p class="mut">'+esc(v.s)+'</p></div><span class="cp-sim">'+(v.bm?(BM.ok?'Measured: newest benchmark run ('+BM.run+')':'No benchmark run yet'):'Simulated &middot; no live feed')+'</span></div><div class="cpv-acts cpv-a" style="--i:1"><span class="cpv-toast"></span></div><div class="cp-kpis cpv-k">';
              v.k.forEach(function(k,i){h+='<div class="cp-k cpv-a" style="--i:'+(i+1)+'"><small class="mut">'+esc(k[0])+'</small><strong>'+esc(k[1])+'</strong><em class="mut">'+esc(k[2])+'</em></div>'});
              h+='</div><div class="cp-two cpv-two"><div class="cp-card cpv-a" style="--i:4"><h4>'+esc(v.t.split(':')[0])+' details</h4><table class="cpv-t"><thead><tr>'+v.c.map(function(c){return '<th>'+esc(c)+'</th>'}).join('')+'</tr></thead><tbody>';
              v.r.forEach(function(r,i){h+='<tr class="cpv-a" style="--i:'+(5+i)+'">'+r.map(function(c){return '<td>'+cell(c)+'</td>'}).join('')+'</tr>'});
              h+='</tbody></table></div>'+sideHtml(v.side)+'</div>';
              clearInterval(vEl._iv);vEl._tok=(vEl._tok||0)+1;vEl.innerHTML=h;vEl.scrollTop=0;animNums(vEl);buildActs(label);
              requestAnimationFrame(function(){requestAnimationFrame(function(){[].forEach.call(vEl.querySelectorAll('.cpv-bar i'),function(i){i.style.width=i.getAttribute('data-w')+'%'});vEl.classList.add('go')})})}
            function buildActs(label){var A=mkAPI(vEl,vEl._tok);var f=HOOK[label];if(f)f(A);
              [].forEach.call(vEl.querySelectorAll('th'),function(th,ci){th.style.cursor='pointer';th.title='Sort';var asc=1;th.onclick=function(){var tb=vEl.querySelector('tbody'),rs=[].slice.call(tb.rows).filter(function(r){return !r.classList.contains('cpv-x')});
                rs.sort(function(a,b){var x=a.cells[ci].textContent.trim(),y=b.cells[ci].textContent.trim(),nx=parseFloat(x.replace(/[^\d.]/g,'')),ny=parseFloat(y.replace(/[^\d.]/g,''));return (isNaN(nx)||isNaN(ny)?x.localeCompare(y):nx-ny)*asc});asc=-asc;rs.forEach(function(r){tb.appendChild(r)})}})}
            function showView(label,el){var cr=$('cp-crumb');if(cr)cr.textContent=label;
              if(label==='Overview'){hold=false;vEl.hidden=true;bodyEl.hidden=false;sec.querySelectorAll('.cp-it').forEach(function(e){e.classList.remove('on')});
                if(reduce){final();}else{reset();stop();start();}return;}
              hold=true;stop();bodyEl.hidden=true;vEl.hidden=false;vEl.classList.remove('go');
              sec.querySelectorAll('.cp-it').forEach(function(e){e.classList.toggle('on',e===el)});setFlow('');renderView(label)}
            sec.querySelectorAll('.cp-it').forEach(function(el){var lb=el.querySelector('.cp-l');var label=(lb||el).textContent.trim();el.style.cursor='pointer';itemOf[label]=el;el.addEventListener('click',function(){cur=label;showView(label,el)})});
            cp.addEventListener('pointerdown',function(){manual=true;tourTok++;clearTimeout(idleT);idleT=setTimeout(function(){manual=false;if(cur!=='Overview'&&hold){var i=ORDER.indexOf(cur);tourTok++;runTour(i+1,tourTok)}},12000)},true);
            bmLoad();
            if(reduce||!('IntersectionObserver' in window)){final();sec.querySelectorAll('.rd-reveal').forEach(function(e){e.classList.add('rd-in')});return;}
            final();
            var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting)e.target.classList.add('rd-in')})},{threshold:0.01,rootMargin:'0px 0px -32px 0px'});
            sec.querySelectorAll('.rd-reveal').forEach(function(e){io.observe(e)});
            new IntersectionObserver(function(es){es.forEach(function(e){e.isIntersecting?start():pause()})},{threshold:0.1}).observe(cp);
          })();
        