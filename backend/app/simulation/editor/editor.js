import "./map-viewport.js";
import "./element-art.js";
import {labels,objectKinds,agentKinds,zoneKinds,clone,blank,checkDraft,collection,selectedItem,
  add,move,resize,setEndpoint,remove,createHistory,point} from "./model.js";

const art=globalThis.ForksightArt;
const $=id=>document.getElementById(id),ns="http://www.w3.org/2000/svg",storageKey="forksight-layout-v02";
let initial=blank(),restoreMessage="";
try{const saved=localStorage.getItem(storageKey);if(saved){initial=checkDraft(JSON.parse(saved));restoreMessage="이 브라우저에 임시 저장한 배치를 복원했습니다.";}}catch{restoreMessage="임시 저장을 읽지 못했습니다. JSON 파일을 불러올 수 있습니다.";}
const history=createHistory(initial);
let scene=history.scene,selection=null,mode=null,drag=null,routes={},busy=false,version=0,routeDraft=null,invalidRoutes=new Set();
const camera=globalThis.ForksightViewport.create($("canvas"),{
  base:[-1,-1,scene.layout.width_m+2,scene.layout.height_m+2],
  onChange({zoom,hand}){
    $("map-zoom").textContent=Math.round(zoom*100)+"%";
    $("zoom-out").disabled=zoom<=1.00001;$("zoom-in").disabled=zoom>=11.999;
    $("pan-map").setAttribute("aria-pressed",String(hand));
  }
});
$("zoom-in").addEventListener("click",()=>camera.zoomIn());
$("zoom-out").addEventListener("click",()=>camera.zoomOut());
$("fit-map").addEventListener("click",()=>camera.fit());
$("pan-map").addEventListener("click",()=>camera.toggleHand());
$("zoom-selected").addEventListener("click",()=>{
  const item=selectedItem(scene,selection);if(!item)return;
  if(selection.group==="agents"){
    const [x,y]=item.waypoints_m[0],size=Math.max(item.length_m+2*Math.max(item.front_overhang_m??0,item.rear_overhang_m??0),item.width_m,item.load_width_m??0);
    camera.focus({x:x-size/2,y:scene.layout.height_m-y-size/2,width:size,height:size});
  }else{
    const [x,y,right,top]=item.bounds_m;
    camera.focus({x,y:scene.layout.height_m-top,width:right-x,height:top-y});
  }
});
function status(message,error=false){$("status").textContent=message;$("status").className=error?"error":"";}
function showErrors(errors){$("errors").replaceChildren();for(const message of errors){const li=document.createElement("li");li.textContent=message;$("errors").appendChild(li);}}
function showWarnings(warnings){
  $("warnings").replaceChildren();$("warning-panel").hidden=!warnings.length;
  for(const warning of warnings){const li=document.createElement("li");li.textContent=warning.message;li.dataset.code=warning.code;$("warnings").appendChild(li);}
}
function autosave(){try{localStorage.setItem(storageKey,JSON.stringify(scene));}catch{status("브라우저 임시 저장을 사용할 수 없습니다. JSON 저장으로 보관하세요.",true);}}
function invalidate(){routes={};invalidRoutes.clear();version++;showErrors([]);showWarnings([]);$("results").hidden=true;$("replay").removeAttribute("src");}
function commit(next,message="배치를 변경했습니다. 경로를 다시 검사하세요."){
  if(busy)return;
  if(mode==="route"){mode=null;routeDraft=null;}
  const checked=checkDraft(next);
  if(JSON.stringify(checked)===JSON.stringify(history.scene)){scene=history.scene;render();return;}
  scene=checked;history.commit(scene);scene=history.scene;
  invalidate();autosave();render();status(message);
}
function field(container,label,value,change,{type="number",step="any",min,max,name}={}){
  const wrapper=document.createElement("label");wrapper.className="field";
  const caption=document.createElement("span");caption.textContent=label;wrapper.appendChild(caption);
  const input=document.createElement("input");input.type=type;input.setAttribute("aria-label",label);
  if(name)input.dataset.field=name;
  if(type==="checkbox")input.checked=Boolean(value);else input.value=value;
  if(type==="number"){input.step=step;if(min!==undefined)input.min=min;if(max!==undefined)input.max=max;}
  input.disabled=busy;
  input.addEventListener("change",()=>{
    if(busy)return;
    const val=type==="checkbox"?input.checked:type==="number"?Number(input.value):input.value;
    try{if(type==="number"&&(!Number.isFinite(val)||input.value===""))throw Error("유효한 숫자를 입력하세요.");change(val);}
    catch(error){status(error.message,true);render();}
  });
  wrapper.appendChild(input);container.appendChild(wrapper);return input;
}
function updateSelected(change){const next=clone(scene),item=selectedItem(next,selection);if(item){change(item,next);commit(next);}}
function worldFields(){
  const target=$("world-fields"),expanded=target.querySelector("details")?.open??false;target.replaceChildren();
  const update=(part,key,val)=>{const next=clone(scene);next[part][key]=val;commit(next);};
  field(target,"가로 (m)",scene.layout.width_m,v=>update("layout","width_m",v),{min:5,name:"world-width"});
  field(target,"세로 (m)",scene.layout.height_m,v=>update("layout","height_m",v),{min:5,name:"world-height"});
  const advanced=document.createElement("details"),summary=document.createElement("summary");
  summary.textContent="상세 설정";advanced.open=expanded;advanced.appendChild(summary);target.appendChild(advanced);
  field(advanced,"격자 (m)",scene.layout.grid_m,v=>update("layout","grid_m",v),{min:0.1,step:0.5,name:"world-grid"});
  field(advanced,"실행시간 (초)",scene.simulation.duration_s,v=>update("simulation","duration_s",v),{min:1,name:"duration"});
  field(advanced,"주체 간 자동 회피",scene.simulation.interaction_mode==="avoid",v=>update("simulation","interaction_mode",v?"avoid":"observe"),{type:"checkbox",name:"avoidance"});
  const priority=field(advanced,"작업자 우선",scene.simulation.pedestrian_priority,v=>update("simulation","pedestrian_priority",v),{type:"checkbox",name:"priority"});
  priority.disabled=busy||scene.simulation.interaction_mode!=="avoid";
  const note=document.createElement("p");note.className="hint";note.textContent=scene.simulation.interaction_mode==="avoid"?"자동 회피 중에는 통로가 막히면 대기할 수 있습니다.":"사건 표시·속도 유지: 주체끼리 겹쳐도 경로대로 이동합니다. 설정한 속도 제한은 유지합니다.";advanced.appendChild(note);
}
const picker=document.createElement("select");picker.id="entity-picker";picker.setAttribute("aria-label","요소 목록");picker.style.width="100%";
$("element-selection").appendChild(picker);
picker.addEventListener("change",()=>{const parts=JSON.parse(picker.value||"null");selection=parts;mode=null;routeDraft=null;render();});
function fieldSection(parent,title){
  const section=document.createElement("section"),heading=document.createElement("h3");
  section.className="field-section";heading.textContent=title;section.appendChild(heading);parent.appendChild(section);return section;
}
function inspector(){
  picker.replaceChildren(new Option("지도 또는 목록에서 선택",""));
  for(const group of ["objects","zones","agents"])for(const item of collection(scene,group)){
    const value=JSON.stringify({group,id:item.id});
    picker.add(new Option(labels[item.kind]+" · "+item.id,value));
    if(selection?.group===group&&selection.id===item.id)picker.value=value;
  }
  picker.disabled=busy;
  const target=$("selection-fields");target.replaceChildren();
  const item=selectedItem(scene,selection);
  $("delete").hidden=!item;$("agent-tools").hidden=!item||selection.group!=="agents";$("route-controls").hidden=$("agent-tools").hidden;
  $("inspector-empty").hidden=Boolean(item);
  $("cancel-route").hidden=mode!=="route";
  if(item&&selection.group==="agents"){
    const complete=item.waypoints_m.some(p=>p[0]!==item.waypoints_m[0][0]||p[1]!==item.waypoints_m[0][1]);
    $("route-state").textContent=mode==="route"?"그리는 중 · 더블클릭으로 확정하세요.":complete?`수동 경로 · ${item.waypoints_m.length-1}개 구간`:"경로 미설정 · 경로 그리기를 눌러 주세요.";
  }
  if(!item)return;
  const title=document.createElement("div"),caption=document.createElement("div"),name=document.createElement("strong"),id=document.createElement("small");
  title.className="selection-title";name.textContent=labels[item.kind];id.textContent=item.id;
  caption.append(name,id);title.append(art.icon(item.kind),caption);target.appendChild(title);
  if(selection.group==="agents"){
    const start=item.waypoints_m[0],goal=item.waypoints_m.at(-1),position=fieldSection(target,"출발 위치 · 목적지 (m)");
    for(const [label,endpoint,index,value] of [
      ["출발 X","start",0,start[0]],["출발 Y","start",1,start[1]],
      ["목적지 X","goal",0,goal[0]],["목적지 Y","goal",1,goal[1]]
    ])field(position,label,value,v=>{
      const loc=[...(endpoint==="start"?start:goal)];loc[index]=v;
      commit(setEndpoint(scene,selection,endpoint,loc));
    },{step:scene.layout.grid_m});
    const size=fieldSection(target,"점유 크기 · 운행 조건");
    for(const [label,key] of [["차체 길이 (m)","length_m"],["차체 폭 (m)","width_m"],["출발시각 (초)","start_time_s"]])
      field(size,label,item[key],v=>{if(v<0||(key!=="start_time_s"&&v===0))throw Error("크기는 양수, 출발시각은 0 이상이어야 합니다.");updateSelected(i=>i[key]=v);},{min:key==="start_time_s"?0:0.1});
    const speed=item.speed_kmh??item.speed_mps*3.6;
    field(size,"속도 (km/h)",Number(speed.toFixed(3)),v=>{
      if(v<=0)throw Error("속도는 0보다 커야 합니다.");
      updateSelected(i=>{delete i.speed_mps;i.speed_kmh=v;});
    },{min:0.1,step:0.1});
    if(item.kind!=="worker"){
      const footprint=fieldSection(target,"포크 · 화물 점유 영역");
      const note=document.createElement("p");note.className="hint";note.textContent="기존 길이에 포함되지 않은 추가 돌출만 입력하세요. 전체 적재물 폭이 차체보다 넓으면 함께 반영합니다.";footprint.appendChild(note);
      for(const [label,key] of [["추가 전방 돌출 (m)","front_overhang_m"],["추가 후방 돌출 (m)","rear_overhang_m"],["적재물 전체 폭 (m)","load_width_m"]])
        field(footprint,label,item[key]??0,v=>{if(v<0)throw Error("0 이상을 입력하세요.");updateSelected(i=>i[key]=v);},{min:0,step:0.1});
    }
  }else{
    const [x,y,right,top]=item.bounds_m,position=fieldSection(target,"배치 위치");
    field(position,"위치 X (m)",x,v=>commit(move(scene,selection,v-x,0)),{step:scene.layout.grid_m});
    field(position,"위치 Y (m)",y,v=>commit(move(scene,selection,0,v-y)),{step:scene.layout.grid_m});
    const size=fieldSection(target,"크기 · 속성");
    field(size,"가로 크기 (m)",right-x,v=>{if(v<=0)throw Error("크기는 양수여야 합니다.");commit(resize(scene,selection,x+v,top));},{min:scene.layout.grid_m,step:scene.layout.grid_m});
    field(size,"세로 크기 (m)",top-y,v=>{if(v<=0)throw Error("크기는 양수여야 합니다.");commit(resize(scene,selection,right,y+v));},{min:scene.layout.grid_m,step:scene.layout.grid_m});
    if(selection.group==="objects")
      field(size,"높이 (m)",item.height_m??2,v=>{if(v<=0)throw Error("높이는 양수여야 합니다.");updateSelected(i=>i.height_m=v);},{min:0.1});
    if(item.kind==="vehicle_lane")field(size,"양방향 통로 (폭 경고)",item.traffic_flow==="two_way",v=>updateSelected(i=>i.traffic_flow=v?"two_way":"one_way"),{type:"checkbox"});
    if(item.kind==="door")field(size,"문 열림",item.open??false,v=>updateSelected(i=>i.open=v),{type:"checkbox"});
    if(item.kind==="speed_limit")field(size,"제한속도 (km/h)",Number((item.speed_kmh??item.speed_mps*3.6).toFixed(3)),v=>{
      if(v<=0)throw Error("제한속도는 양수여야 합니다.");
      updateSelected(i=>{delete i.speed_mps;i.speed_kmh=v;});
    },{min:0.1,step:0.1});
  }
}
const colors={wall:"#46505c",column:"#73808e",rack:"#deb578",pallet:"#cba16d",workstation:"#9bb1bc",conveyor:"#819da7",door:"#8bcdc0",
 vehicle_lane:"#cbd1d8",pedestrian_zone:"#a4dfa7",crossing:"#ffe6a5",restricted:"#f2b4af",speed_limit:"#ffc89f",
 forklift:"#f4511e",worker:"#2476c3",truck:"#8059ac",agv:"#13806b"};
function svgElement(name,attrs,parent,text){
  const node=document.createElementNS(ns,name);for(const [key,value] of Object.entries(attrs))node.setAttribute(key,String(value));
  if(text!==undefined)node.textContent=text;parent.appendChild(node);return node;
}
function draw(){
  const svg=$("canvas"),{width_m:w,height_m:h,grid_m:grid}=scene.layout;
  svg.replaceChildren();camera.setBounds([-1,-1,w+2,h+2]);svg.dataset.mode=mode??"select";
  svgElement("rect",{x:0,y:0,width:w,height:h,fill:"#f9fbfd",stroke:"#8493a4","stroke-width":.1},svg);
  const major=Math.max(grid,Math.ceil(Math.max(w,h)/80/grid)*grid);
  for(let x=major;x<w;x+=major)svgElement("line",{x1:x,y1:0,x2:x,y2:h,stroke:"#dce5ee","stroke-width":.035},svg);
  for(let y=major;y<h;y+=major)svgElement("line",{x1:0,y1:y,x2:w,y2:y,stroke:"#dce5ee","stroke-width":.035},svg);
  for(const group of ["zones","objects","agents"])for(const item of collection(scene,group)){
    const chosen=selection?.id===item.id&&selection.group===group;
    const g=svgElement("g",{"data-id":item.id,"data-group":group,style:"cursor:grab"},svg);
    if(group==="agents"){
      const [x,y]=item.waypoints_m[0];
      const direction=routes[item.id]??item.waypoints_m;
      const target=direction.find(p=>p[0]!==x||p[1]!==y)??[x+1,y];
      const angle=-Math.atan2(target[1]-y,target[0]-x)*180/Math.PI;
      const body=svgElement("g",{transform:`translate(${x} ${h-y}) rotate(${angle})`},g);
      svgElement("rect",{x:-item.length_m/2,y:-item.width_m/2,width:item.length_m,height:item.width_m,fill:"transparent","data-hit-target":"agent"},body);
      const picture=svgElement("g",{transform:`translate(${-item.length_m/2} ${-item.width_m/2})`},body);
      art.draw(picture,item,item.length_m,item.width_m);
      if(item.front_overhang_m||item.rear_overhang_m||item.load_width_m>item.width_m){
        const rear=item.length_m/2+(item.rear_overhang_m??0),front=item.length_m/2+(item.front_overhang_m??0),width=Math.max(item.width_m,item.load_width_m??0);
        svgElement("rect",{x:-rear,y:-width/2,width:rear+front,height:width,fill:"#ff851222",stroke:"#c86a20","stroke-width":1.5,"vector-effect":"non-scaling-stroke","stroke-dasharray":"4 3","pointer-events":"none"},body);
      }
      if(chosen)svgElement("rect",{x:-item.length_m/2-.12,y:-item.width_m/2-.12,width:item.length_m+.24,height:item.width_m+.24,fill:"none",stroke:"#f4511e","stroke-width":2,"vector-effect":"non-scaling-stroke","stroke-dasharray":"4 2","pointer-events":"none"},body);
      svgElement("text",{x,y:h-y-Math.max(item.width_m,item.length_m*Math.abs(Math.sin(angle*Math.PI/180)))/2-.4,"font-size":.65,"font-weight":700,"text-anchor":"middle","pointer-events":"none",fill:"#38464f"},g,art.displayId(item));
      const drafting=mode==="route"&&chosen&&routeDraft;
      const route=drafting?[...routeDraft.points,...(routeDraft.cursor?[routeDraft.cursor]:[])]:routes[item.id]??item.waypoints_m;
      if($("show-routes").checked||drafting){
        const path=svgElement("polyline",{points:route.map(p=>p[0]+","+(h-p[1])).join(" "),fill:"none",stroke:invalidRoutes.has(item.id)?"#cf2727":colors[item.kind],"stroke-width":chosen?3:2,"vector-effect":"non-scaling-stroke","stroke-linejoin":"round","stroke-linecap":"round","data-route":item.id,"pointer-events":"none"},g);
        g.prepend(path);
      }
      if(chosen){
        for(const p of (drafting?routeDraft.points:item.waypoints_m).slice(1,-1))
          svgElement("circle",{cx:p[0],cy:h-p[1],r:.16,fill:colors[item.kind],"pointer-events":"none"},g);
      }
      if(chosen&&!drafting&&item.waypoints_m.some(p=>p[0]!==x||p[1]!==y)){
        const goal=item.waypoints_m.at(-1);
        svgElement("circle",{cx:goal[0],cy:h-goal[1],r:.4,fill:"white",stroke:colors[item.kind],"stroke-width":.15,"data-handle":"goal",style:"cursor:crosshair"},g);
        svgElement("text",{x:goal[0],y:h-goal[1]-.6,"font-size":.65,"text-anchor":"middle","pointer-events":"none"},g,"목적지");
      }
    }else{
      const [x,y,right,top]=item.bounds_m;
      svgElement("rect",{x,y:h-top,width:right-x,height:top-y,fill:"transparent","data-hit-target":"layout"},g);
      const picture=svgElement("g",{transform:`translate(${x} ${h-top})`},g);
      art.draw(picture,item,right-x,top-y);
      if(chosen){
        svgElement("rect",{x,y:h-top,width:right-x,height:top-y,fill:"none",stroke:"#f4511e","stroke-width":2,"vector-effect":"non-scaling-stroke","pointer-events":"none"},g);
        svgElement("text",{x,y:h-top-.35,"font-size":.65,fill:"#44515c","font-weight":600,"pointer-events":"none"},g,item.id);
      }
      if(chosen)svgElement("rect",{x:right-.25,y:h-top-.25,width:.5,height:.5,fill:"#eb4e18","data-handle":"resize",style:"cursor:nesw-resize"},g);
    }
  }
  $("canvas-empty").hidden=Boolean(scene.layout.objects.length+scene.layout.zones.length+scene.agents.length);
  $("empty-dimensions").textContent=`작업장 ${w} × ${h} m · 격자 ${grid} m`;
  $("dimensions").textContent=`${w} × ${h} m · 격자 ${grid} m · 요소 ${scene.layout.objects.length+scene.layout.zones.length+scene.agents.length}개`;
  $("mode-hint").classList.toggle("route-active",mode==="route");
  $("mode-hint").textContent=mode==="route"?"경로 입력 중 · 클릭: 방향 전환 지점 · 더블클릭: 목적지 확정 · Esc: 취소":mode?`지도에서 ${mode==="goal"?"목적지":"출발지"}를 클릭하세요. Esc로 취소합니다.`:"요소를 선택해 드래그하세요. 주황색 모서리로 크기를 조절합니다.";
}
function render(){
  if(selection&&!selectedItem(scene,selection))selection=null;
  worldFields();inspector();draw();
  $("zoom-selected").disabled=!selectedItem(scene,selection);
  $("undo").disabled=busy||!history.canUndo;$("redo").disabled=busy||!history.canRedo;
  for(const id of ["run","validate","example","blank","load","save","delete","start-mode","goal-mode","draw-route","recommend-route","cancel-route"])
    $(id).disabled=busy;
  if(mode==="route")for(const id of ["run","validate","save","load","blank","example","delete","start-mode","goal-mode","recommend-route","undo","redo"])$(id).disabled=true;
}
function mapPoint(event){
  const p=new DOMPoint(event.clientX,event.clientY).matrixTransform($("canvas").getScreenCTM().inverse());
  return [p.x,scene.layout.height_m-p.y];
}
$("canvas").addEventListener("pointerdown",event=>{
  if(busy||event.button!==0)return;
  if(mode==="route")return;
  const location=mapPoint(event);
  if(mode&&selection?.group==="agents"){
    commit(setEndpoint(scene,selection,mode,location));mode=null;render();return;
  }
  const entity=event.target.closest("[data-group]");
  if(!entity){selection=null;mode=null;render();return;}
  selection={group:entity.dataset.group,id:entity.dataset.id};
  drag={base:clone(scene),start:location,selection:clone(selection),handle:event.target.dataset.handle};
  $("canvas").setPointerCapture(event.pointerId);draw();inspector();$("zoom-selected").disabled=false;
});
$("canvas").addEventListener("pointermove",event=>{
  if(mode==="route"&&routeDraft&&!busy){routeDraft.cursor=point(scene,...mapPoint(event));draw();return;}
  if(!drag||busy)return;
  const location=mapPoint(event);
  try{
    scene=drag.handle==="resize"?resize(drag.base,drag.selection,...location):
      drag.handle==="goal"?setEndpoint(drag.base,drag.selection,"goal",location):
      move(drag.base,drag.selection,location[0]-drag.start[0],location[1]-drag.start[1]);
    draw();
  }catch(error){status(error.message,true);}
});
function endDrag(event,cancel=false){
  if(!drag)return;
  const base=drag.base,next=scene;drag=null;
  if($("canvas").hasPointerCapture(event.pointerId))$("canvas").releasePointerCapture(event.pointerId);
  scene=base;
  if(cancel){scene=history.scene;render();return;}
  commit(next);
}
$("canvas").addEventListener("pointerup",event=>endDrag(event));
$("canvas").addEventListener("pointercancel",event=>endDrag(event,true));
function cancelRoute(){mode=null;routeDraft=null;render();status("경로 입력을 취소했습니다. 기존 경로를 유지합니다.");}
$("draw-route").addEventListener("click",()=>{
  const item=selectedItem(scene,selection);if(busy||selection?.group!=="agents"||!item)return;
  if($("pan-map").getAttribute("aria-pressed")==="true")camera.toggleHand();
  mode="route";routeDraft={points:[[...item.waypoints_m[0]]],cursor:null};render();
  $("canvas").focus();status("출발 위치부터 선이 이어집니다. 꺾이는 지점을 클릭하고 목적지를 더블클릭하세요.");
});
$("cancel-route").addEventListener("click",cancelRoute);
function appendRoutePoint(event){
  const p=point(scene,...mapPoint(event)),last=routeDraft.points.at(-1);
  if(p[0]!==last[0]||p[1]!==last[1])routeDraft.points.push(p);
  routeDraft.cursor=null;
}
$("canvas").addEventListener("click",event=>{
  if(mode!=="route"||!routeDraft||busy||event.detail>1)return;
  appendRoutePoint(event);draw();
});
$("canvas").addEventListener("dblclick",async event=>{
  if(mode!=="route"||!routeDraft||busy)return;
  event.preventDefault();appendRoutePoint(event);
  if(routeDraft.points.length<2){status("출발 위치와 다른 목적지를 더블클릭하세요.",true);return;}
  const next=clone(scene),item=selectedItem(next,selection);
  item.waypoints_m=routeDraft.points;item.route_mode="manual";
  mode=null;routeDraft=null;commit(next,"수동 경로를 확정했습니다. 그린 선을 그대로 검사합니다.");
  busy=true;render();try{await check();}catch(error){status(error.message,true);}finally{busy=false;render();}
});
$("recommend-route").addEventListener("click",async()=>{
  if(busy||selection?.group!=="agents")return;
  const id=selection.id;mode=null;routeDraft=null;busy=true;render();status("선택한 주체의 출발·목적지를 기준으로 경로를 추천하고 있습니다.");
  try{
    const response=await fetch("/api/simulation/recommend-route",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({scenario:scene,agent_id:id})});
    const result=await response.json();if(!response.ok)throw Error(result.detail??"경로 추천에 실패했습니다.");
    const next=clone(scene),item=selectedItem(next,{group:"agents",id});item.waypoints_m=result.waypoints_m;item.route_mode="manual";
    busy=false;commit(next,"추천 경로를 적용했습니다. 이후에는 이 경로를 그대로 사용하며, 실행 취소로 이전 경로를 복원할 수 있습니다.");
  }catch(error){status(error.message,true);}finally{busy=false;render();}
});
function addAt(kind,point){
  if(busy)return;
  try{const added=add(scene,kind,point);selection=added.selection;commit(added.scene,labels[kind]+"을 추가했습니다. "+(added.selection.group==="agents"?"오른쪽 ‘경로 그리기’를 눌러 이동 경로를 설정하세요.":"드래그해 배치하세요."));}
  catch(error){status(error.message,true);}
}
$("canvas").addEventListener("dragover",event=>{if(!busy)event.preventDefault();});
$("canvas").addEventListener("drop",event=>{
  event.preventDefault();const kind=event.dataTransfer.getData("application/forksight-kind");
  if([...objectKinds,...agentKinds,...zoneKinds].includes(kind))addAt(kind,mapPoint(event));
});
for(const [heading,kinds] of [["공간·구조",objectKinds.filter(k=>["wall","column","door"].includes(k))],["보관·설비",objectKinds.filter(k=>!["wall","column","door"].includes(k))],["이동 주체",agentKinds],["통로·안전",zoneKinds]]){
  const h=document.createElement("h3");h.textContent=heading;$("palette").appendChild(h);
  const div=document.createElement("div");div.className="palette-buttons"+(heading==="이동 주체"?" agents":"");$("palette").appendChild(div);
  for(const kind of kinds){
    const button=document.createElement("button");button.textContent=labels[kind];button.prepend(art.icon(kind));button.dataset.kind=kind;button.draggable=true;
    button.addEventListener("dragstart",event=>event.dataTransfer.setData("application/forksight-kind",kind));
    button.addEventListener("click",()=>{
      const view=camera.view;
      addAt(kind,[view.x+view.width/2,scene.layout.height_m-view.y-view.height/2]);
    });
    div.appendChild(button);
  }
}
$("undo").addEventListener("click",()=>{if(busy)return;history.undo();scene=history.scene;invalidate();autosave();render();status("실행을 취소했습니다.");});
$("redo").addEventListener("click",()=>{if(busy)return;history.redo();scene=history.scene;invalidate();autosave();render();status("다시 실행했습니다.");});
$("delete").addEventListener("click",()=>{commit(remove(scene,selection),"선택한 요소를 삭제했습니다. 실행 취소로 복원할 수 있습니다.");selection=null;render();});
for(const endpoint of ["start","goal"])$(endpoint+"-mode").addEventListener("click",()=>{if(busy)return;mode=endpoint;routeDraft=null;render();});
$("show-routes").addEventListener("change",draw);
$("blank").addEventListener("click",()=>{selection=null;commit(blank(),"빈 작업장입니다. 실행 취소로 이전 배치를 복원할 수 있습니다.");camera.fit();});
$("example").addEventListener("click",async()=>{
  if(busy)return;
  try{const response=await fetch("/api/simulation/example");if(!response.ok)throw Error("예제를 불러오지 못했습니다.");selection=null;commit(checkDraft(await response.json()),"창고 예제를 불러왔습니다. 자유롭게 이동·수정하세요.");camera.fit();}
  catch(error){status(error.message,true);}
});
$("save").addEventListener("click",()=>{
  const blob=new Blob([JSON.stringify(scene,null,2)],{type:"application/json"});
  const url=URL.createObjectURL(blob),link=document.createElement("a");
  link.href=url;link.download=(scene.scenario_id.replace(/[^a-zA-Z0-9_-]/g,"_")||"warehouse")+".json";
  link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  status("JSON 파일을 내 컴퓨터에 다운로드했습니다. GitHub로 전송하지 않았습니다.");
});
$("load").addEventListener("click",()=>$("file").click());
$("file").addEventListener("change",async()=>{
  const file=$("file").files[0];if(!file)return;
  try{if(file.size>2_000_000)throw Error("2MB 이하의 배치 JSON을 선택하세요.");const next=checkDraft(JSON.parse(await file.text()));selection=null;commit(next,"JSON 배치를 불러왔습니다. 경로를 검사하세요.");camera.fit();}
  catch(error){status(error.message,true);}
  finally{$("file").value="";}
});
async function check(){
  const atVersion=version;
  const response=await fetch("/api/simulation/validate",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(scene)});
  if(!response.ok)throw Error("배치 검사를 처리하지 못했습니다.");
  const result=await response.json();
  if(atVersion!==version)throw Error("검사 중 배치가 바뀌었습니다. 다시 검사하세요.");
  routes=result.routes??{};invalidRoutes=new Set(scene.agents.filter(a=>(result.errors??[]).some(e=>e.startsWith(a.id+":"))).map(a=>a.id));showErrors(result.errors??[]);showWarnings(result.warnings??[]);draw();
  status(result.valid?`차체 충돌 검사를 통과했습니다. 시뮬레이션을 실행할 수 있습니다.${result.warnings?.length?" 아래 운행 여유·미검증 경고 "+result.warnings.length+"건을 확인하세요.":""}`:"배치에 문제가 있습니다. 아래 내용을 수정하세요.",!result.valid);
  return result.valid;
}
$("validate").addEventListener("click",async()=>{
  if(busy)return;busy=true;render();status("장애물과 통행 구역을 반영해 경로를 검사하고 있습니다.");
  try{await check();}catch(error){status(error.message,true);}finally{busy=false;render();}
});
$("run").addEventListener("click",async()=>{
  if(busy)return;busy=true;mode=null;routeDraft=null;render();$("results").hidden=true;
  try{
    if(!await check())return;
    status("시뮬레이션 계산 중입니다. 배치와 결과는 이 컴퓨터에만 저장됩니다.");
    const response=await fetch("/api/simulation/run",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(scene)});
    const result=await response.json();if(!response.ok)throw Error(result.detail??"실행하지 못했습니다.");
    const s=result.summary;showWarnings(s.layout_warnings??[]);
    $("summary").textContent=`완료 ${s.completed_count} / 미완료 ${s.incomplete_count} · 근접 사건 ${s.near_event_count}건 · 노출 ${s.pair_exposure_s.toFixed(2)}초 · 대기 ${s.total_waiting_time_s.toFixed(2)}초`;
    $("replay-link").href=result.replay_url;$("replay").src=result.replay_url;$("results").hidden=false;
    status("실행을 완료했습니다. 아래 재생 화면 또는 새 창에서 확인하세요. 결과는 로컬 outputs/editor에 저장됐습니다.");
    $("results").scrollIntoView({behavior:"smooth",block:"start"});
  }catch(error){status(error.message+" 로컬 실행 창이 켜져 있는지 확인하세요.",true);}
  finally{busy=false;render();}
});
document.addEventListener("keydown",event=>{
  const editing=event.target.matches("input,textarea,select")||event.target.isContentEditable;
  if(event.key==="Escape"){mode=null;routeDraft=null;if(drag){scene=history.scene;drag=null;}render();}
  if(editing||busy)return;
  if(mode==="route"&&event.key==="Backspace"){
    event.preventDefault();if(routeDraft.points.length>1)routeDraft.points.pop();routeDraft.cursor=null;draw();return;
  }
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="z"){event.preventDefault();$(event.shiftKey?"redo":"undo").click();}
  else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==="y"){event.preventDefault();$("redo").click();}
  else if(event.key==="Delete"&&selection){event.preventDefault();$("delete").click();}
});
render();status(restoreMessage||"왼쪽 요소를 지도에 놓거나 ‘창고 예제’를 불러오세요.");
