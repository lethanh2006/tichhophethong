// Giao diện bàn điều khiển (chạy trên trình duyệt). Mọi dữ liệu lấy từ API của console (cổng 8765):
//   GET /api/state (6 giây làm mới một lần), POST /api/register, /api/retry/{id}, /api/config,
//   /api/services/hub/start|stop, /api/reset. Trình duyệt KHÔNG gọi thẳng các dịch vụ nghiệp vụ.

// Tiện ích: lấy phần tử theo id; bảng tên hiển thị tiếng Việt cho dịch vụ, kết quả gửi và trạng thái.
const $ = id => document.getElementById(id);
const names = {academic:'Academic',lms:'LMS',finance:'Finance',notification:'Notification',hub:'Integration Hub'};
const resultNames = {delivered:'Đã tiếp nhận',duplicate:'Đã có · không ghi trùng',unreachable:'Không kết nối được',timeout:'Hết thời gian chờ',rejected:'Dịch vụ từ chối',invalid_response:'Phản hồi không hợp lệ',unknown:'Chưa rõ kết quả'};
const stateNames = {completed:'Hoàn tất tích hợp',partial:'Hoàn tất một phần',failed:'Tích hợp thất bại',pending:'Đang xử lý',in_progress:'Đang xử lý',interrupted:'Bị gián đoạn · cần thử lại',uncertain:'Chưa xác định kết quả'};
const money = n => new Intl.NumberFormat('vi-VN',{style:'currency',currency:'VND'}).format(n);
const esc = v => String(v ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// Trạng thái giao diện: chế độ đang xem, dữ liệu mới nhất, yêu cầu đang chọn theo từng chế độ, cờ đang bận.
let mode='p2p', data=null, selected={}, busy=false, loaded=false;

// Gọi API console (GET nếu không có body, POST JSON nếu có). Lỗi → ném Error kèm thông điệp từ máy chủ.
async function api(path,body){
  const response = await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  const json = await response.json();
  if(!response.ok && !json.event){
    const detail = Array.isArray(json.detail)?json.detail.map(e=>e.msg).join('; '):json.detail;
    const error=new Error(detail || 'Không thể hoàn thành thao tác.');error.existingEventId=json.existing_event_id;throw error;
  }
  return json;
}
// Hiện thông báo ở đầu trang (màu đỏ nếu là lỗi).
function notice(message,error=false){$('notice').hidden=false;$('notice').textContent=message;$('notice').className='notice'+(error?' error':'');}
// Chạy một thao tác người dùng: khóa mọi nút, chạy, rồi làm mới dữ liệu. Nếu trùng đăng ký thì chọn lại yêu cầu cũ.
async function action(fn){if(busy)return;busy=true;document.querySelectorAll('button').forEach(b=>b.disabled=true);$('registration-form').setAttribute('aria-busy','true');try{await fn();await refresh();}catch(e){if(e.existingEventId){await refresh();const existing=(data?.registrations||[]).find(r=>r.event.event_id===e.existingEventId);if(existing){selected[existing.event.mode]=existing;mode=existing.event.mode;render();}}notice(e.message,true);}finally{busy=false;document.querySelectorAll('button').forEach(b=>b.disabled=false);$('registration-form').setAttribute('aria-busy','false');}}
// Yêu cầu đang được chọn ở chế độ hiện tại (mặc định là yêu cầu mới nhất của chế độ đó).
function getSelected(){const choice=selected[mode];return (choice&&(data?.registrations||[]).find(r=>r.event.event_id===choice.event.event_id))||choice||(data?.registrations||[]).find(r=>r.event.mode===mode)||null;}
// Các dòng trace của yêu cầu đang chọn, dùng để đếm 'cạnh đã thử / kỳ vọng'.
function selectedTraces(){const record=getSelected();return (data?.traces||[]).filter(t=>t.mode===mode&&(!record||t.event_id===record.event.event_id));}
// Lấy /api/state (kèm trace đầy đủ của yêu cầu đang chọn), nạp danh sách SV/học phần lần đầu, rồi vẽ lại.
async function refresh(){try{data=await api('/api/state');const chosen=getSelected();if(chosen){const eventLogs=await api('/api/traces/'+chosen.event.event_id);data.traces=[...data.traces.filter(t=>t.event_id!==chosen.event.event_id),...eventLogs].sort((a,b)=>b.time.localeCompare(a.time));}if(!loaded){$('student').innerHTML=data.catalog.students.map(s=>`<option value="${s.id}">${s.id} · ${esc(s.name)}</option>`).join('');$('course').innerHTML=data.catalog.courses.map(c=>`<option value="${c.id}">${c.id} · ${esc(c.name)}</option>`).join('');loaded=true;}render();}catch(e){notice('Không kết nối được bàn điều khiển. Kiểm tra tiến trình demo rồi làm mới.',true);}}
// Vẽ lại toàn bộ giao diện theo chế độ đang chọn: số cạnh, nơi quản lý tuyến, công tắc Notification, học phí...
function render(){if(!data)return;document.body.classList.toggle('hub',mode==='hub');const topo=data.topologies[mode];const record=getSelected();document.querySelectorAll('.mode').forEach(b=>{b.classList.toggle('active',b.dataset.mode===mode);b.setAttribute('aria-pressed',b.dataset.mode===mode?'true':'false');});$('mode-description').textContent=mode==='p2p'?'Academic kết nối trực tiếp tới từng ứng dụng.':'Academic gửi tới Hub; Hub quản lý các tuyến đến ứng dụng.';$('version').textContent=topo.version+' · '+(topo.targets.includes('notification')?'Có Notification':'3 ứng dụng');$('edge-count').textContent=topo.edge_count;$('observed-count').textContent=record?new Set(selectedTraces().map(t=>t.source+'→'+t.target)).size+' / '+(record.expected_edges?.length??'—'):'—';$('route-owner').textContent=names[topo.owner];$('notification').checked=topo.targets.includes('notification');$('config-owner').textContent=`Cập nhật tuyến của ${names[topo.owner]}; dịch vụ thông báo đã được chuẩn bị sẵn.`;const c=data.catalog.courses.find(c=>c.id===$('course').value);if(c)$('amount').textContent=money(c.credits*c.unit_price);drawTopology(topo);renderServices();renderResults(record);renderRecords();renderTraces();}
// Vẽ sơ đồ SVG các nút và cạnh theo cấu hình tuyến hiện tại (P2P: Academic→đích; Hub: Academic→Hub→đích).
function drawTopology(topo){
  const isHub=mode==='hub', color=isHub?'#7156b8':'#2d61ce';
  const pos=isHub?{academic:[100,150],hub:[350,150],lms:[625,55],finance:[625,150],notification:[625,245]}:{academic:[115,150],lms:[415,65],finance:[415,235],notification:[675,150]};
  const visible=['academic',...(isHub?['hub']:[]),...topo.targets];
  const arrow=`<defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="3" orient="auto"><path d="M0 0 L7 3 L0 6" fill="${color}"/></marker></defs>`;
  const lines=topo.edges.map(e=>{let [x1,y1]=pos[e.source],[x2,y2]=pos[e.target];const start=x1+69,end=x2-72;return `<path d="M${start} ${y1} C${(start+end)/2} ${y1},${(start+end)/2} ${y2},${end} ${y2}" stroke="${color}" stroke-width="2" fill="none" marker-end="url(#arrow)"/>`;}).join('');
  const nodes=visible.map(role=>{const [x,y]=pos[role];const up=data.services.find(s=>s.service===role)?.status==='running';const key=role==='academic'?'A':role==='finance'?'₫':role==='lms'?'L':role==='hub'?'H':'N';return `<g transform="translate(${x-68} ${y-30})"><rect width="136" height="60" rx="10" fill="${up?'#ffffff':'#fff3f4'}" stroke="${up?(role==='hub'?color:'#cdd9e9'):'#ca6575'}" stroke-width="${role==='hub'?2:1.3}"/><rect x="10" y="15" width="30" height="30" rx="7" fill="${role==='hub'?'#eee8fa':'#edf2fc'}"/><text x="25" y="36" text-anchor="middle" font-size="16" font-weight="700" fill="${color}">${key}</text><text x="49" y="26" font-size="${role==='notification'?12:13}" font-weight="650" fill="#20354e">${role==='hub'?'Hub':names[role]}</text><text x="49" y="44" font-size="11" fill="${up?'#5b6f87':'#af3747'}">${up?'Đang chạy':'Đã dừng'}</text></g>`;}).join('');
  $('diagram').innerHTML=`<svg viewBox="0 0 770 300" role="img" aria-label="${esc(isHub?'Academic gửi tới Hub; Hub gửi tới '+topo.targets.map(t=>names[t]).join(', '):'Academic gửi trực tiếp tới '+topo.targets.map(t=>names[t]).join(', '))}">${arrow}${lines}${nodes}<text x="20" y="292" fill="#6b7d93" font-size="11">HTTP POST / JSON · Tiến trình độc lập · CSDL riêng</text></svg>`;
}
// Danh sách 5 dịch vụ: trạng thái, cổng, PID; đổi nhãn nút Dừng/Khởi động Hub.
function renderServices(){
 $('service-list').innerHTML=data.services.map(s=>`<div class="service-item ${s.status==='running'?'':'offline'}"><div class="service-name">${names[s.service]}</div><div class="service-label">${s.status==='running'?'Đang hoạt động':'Đã dừng'}</div><div class="service-info"><span>Cổng ${s.port}</span><span>PID ${s.pid??'—'}</span></div></div>`).join('');
 const up=data.services.find(s=>s.service==='hub')?.status==='running';$('hub-control').textContent=up?'Dừng Hub':'Khởi động Hub';$('hub-control').className='button '+(up?'danger':'secondary');
}
// Kết quả yêu cầu đang chọn: trạng thái tổng, từng đích (HTTP, kết quả, thời gian), JSON phản hồi.
function renderResults(record){
 $('retry').hidden=!record;
 if(!record){$('event-meta').textContent='Gửi một yêu cầu để quan sát kết quả tại từng ứng dụng.';$('result-state').textContent='Chưa có yêu cầu';$('result-state').className='status-label idle';$('deliveries').innerHTML='<div class="empty">LMS ghi danh học phần. Finance tạo khoản học phí.<br>Notification xác nhận tiếp nhận yêu cầu khi được kết nối.</div>';$('response-json').textContent='Chưa có dữ liệu.';return;}
 $('event-meta').textContent=`${record.event.student_id} / ${record.event.course_id} · Lần gửi ${record.attempt} · ${record.event.event_id}`;
 $('result-state').textContent=stateNames[record.state]||record.state;$('result-state').className='status-label '+record.state;
 $('response-json').textContent=JSON.stringify(record,null,2);
 $('deliveries').innerHTML=record.deliveries.map(d=>{const ok=['delivered','duplicate'].includes(d.result);const explain=d.error||(d.target==='finance'?money(record.event.credits*record.event.unit_price)+' · Chưa thanh toán':d.target==='notification'?'Đã tiếp nhận yêu cầu đăng ký.':'Ghi danh học phần đã được lưu.');return `<article class="delivery ${ok?'':'bad'}"><header><strong>${names[d.target]||esc(d.target)}</strong><span class="pill">${d.http_status??'—'}</span></header><div class="delivery-result">${esc(resultNames[d.result]||d.result)}</div><p>${esc(explain)}</p><p>${names[d.source]} → ${names[d.target]} · ${d.duration_ms} ms</p></article>`;}).join('');
}
// Bảng bản ghi tại LMS/Finance/Notification của chế độ đang xem (dữ liệu hai chế độ tách riêng).
function renderRecords(){let rows=[];let totals=[];for(const role of ['lms','finance','notification']){const all=data.records[role];if(all===null){totals.push(`<span>${names[role]}: chưa lấy được dữ liệu</span>`);continue;}const records=all.filter(r=>r.mode===mode);totals.push(`<span><strong>${records.length}</strong> ${names[role]}</span>`);for(const r of records.slice(0,8)){const value=role==='finance'?money(r.amount)+' · Chưa thanh toán':role==='notification'?'Đã tiếp nhận yêu cầu':'Đã ghi danh';rows.push(`<tr><td><strong>${names[role]}</strong></td><td>${esc(r.student_id)}</td><td>${esc(r.course_id)}</td><td>${value}</td><td><code>${esc(r.event_id.slice(0,13))}…</code></td></tr>`);}}$('data-totals').innerHTML=totals.join('');$('record-rows').innerHTML=rows.join('')||'<tr><td colspan="5">Chưa có bản ghi trong chế độ này.</td></tr>';}
// Bảng dấu vết HTTP: mỗi dòng là một lời gọi thật nguồn → đích.
function renderTraces(){const record=getSelected();const rows=(data?.traces||[]).filter(t=>t.mode===mode&&(!$('trace-filter').checked||!record||t.event_id===record.event.event_id));$('trace-rows').innerHTML=rows.map(t=>`<tr><td><strong>${names[t.source]} → ${names[t.target]}</strong></td><td>${t.http_status??'—'}</td><td>${esc(resultNames[t.result]||t.result)}${t.business_state&&t.business_state!=='completed'?' / '+esc(stateNames[t.business_state]):''}</td><td>${t.duration_ms} ms</td><td>${t.attempt} / <code>${esc(t.event_id.slice(0,13))}…</code></td></tr>`).join('')||'<tr><td colspan="5">Chưa có lời gọi HTTP cho lựa chọn này.</td></tr>';}
// --- Gắn sự kiện cho các nút ---
// Chuyển chế độ P2P / Hub (chỉ đổi phần hiển thị).
document.querySelectorAll('.mode').forEach(button=>button.addEventListener('click',()=>{mode=button.dataset.mode;$('notice').hidden=true;render();}));
$('course').addEventListener('change',render);
$('trace-filter').addEventListener('change',renderTraces);
$('refresh').addEventListener('click',()=>action(async()=>{await refresh();notice('Đã cập nhật trạng thái từ các dịch vụ.');}));
// Gửi yêu cầu đăng ký → POST /api/register, rồi báo kết quả theo trạng thái (completed/partial/failed/uncertain).
$('registration-form').addEventListener('submit',e=>{e.preventDefault();action(async()=>{const record=await api('/api/register',{student_id:$('student').value,course_id:$('course').value,mode});selected[mode]=record;notice(record.state==='completed'?'Các ứng dụng đã tiếp nhận yêu cầu. Học phí đang ở trạng thái chưa thanh toán.':['uncertain','interrupted'].includes(record.state)?'Chưa xác định kết quả giao dữ liệu. Thử lại cùng event ID để đối soát an toàn.':record.state==='partial'?'Một phần dữ liệu đã được ghi. Phục hồi dịch vụ lỗi rồi thử lại cùng event ID.':'Yêu cầu đã lưu tại Academic nhưng tích hợp thất bại. Khởi động dịch vụ rồi thử lại.',record.state!=='completed');});});
// Thử lại cùng event ID → POST /api/retry/{event_id}.
$('retry').addEventListener('click',()=>action(async()=>{const r=getSelected();if(!r)return;selected[mode]=await api('/api/retry/'+r.event.event_id,{});notice('Đã thử lại cùng event ID; xem kết quả từng đích bên dưới.',selected[mode].state!=='completed');}));
// Công tắc 'Thêm Notification' → POST /api/config, hiện diff cấu hình trước/sau.
$('notification').addEventListener('change',()=>{const enabled=$('notification').checked;action(async()=>{const result=await api('/api/config',{mode,notification:enabled});$('config-diff').textContent=result.diff||'Cấu hình không đổi.';notice(`Đã cập nhật ${result.file}. Tuyến mới áp dụng cho yêu cầu mới; Retry giữ tuyến đã nhận; Hub chưa nhận sẽ chụp tuyến khi tiếp nhận lần đầu.`);});});
// Nút Dừng/Khởi động Hub → dừng hoặc bật tiến trình Hub thật.
$('hub-control').addEventListener('click',()=>action(async()=>{const up=data.services.find(s=>s.service==='hub')?.status==='running';await api('/api/services/hub/'+(up?'stop':'start'),{});notice(up?'Đã dừng tiến trình Hub. Có thể thử cả hai chế độ để quan sát tác động.':'Hub đã khởi động. Dùng Thử lại để tiếp tục yêu cầu đã lưu.',up);}));
// Khôi phục dữ liệu thực hành (có hộp xác nhận) → POST /api/reset.
$('reset').addEventListener('click',()=>{if(!confirm('Xóa dữ liệu demo và đưa hai cấu hình về v1?'))return;action(async()=>{await api('/api/reset',{confirm:true});selected={};$('config-diff').textContent='Đã đưa cấu hình về v1.';notice('Đã khôi phục dữ liệu thực hành.');});});
// Tải dữ liệu lần đầu, sau đó tự làm mới mỗi 6 giây khi không có thao tác đang chạy.
refresh();setInterval(()=>{if(!busy)refresh();},6000);
