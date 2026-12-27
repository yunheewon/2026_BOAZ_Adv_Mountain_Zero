/** 엔진 입력 계약과 편집 연산. DOM과 분리해 최종 디자인에서도 재사용한다. */
export const labels = {
  wall:"벽", column:"기둥", rack:"선반", pallet:"팔레트 적치",
  workstation:"작업 설비", conveyor:"컨베이어", door:"출입문",
  forklift:"지게차", worker:"작업자", truck:"운반 트럭", agv:"AGV",
  vehicle_lane:"차량 통로", pedestrian_zone:"보행 구역", crossing:"횡단 구역",
  restricted:"통행 제한", speed_limit:"속도 제한"
};
export const objectKinds=["wall","column","rack","pallet","workstation","conveyor","door"];
export const agentKinds=["forklift","worker","truck"];
export const zoneKinds=["vehicle_lane","pedestrian_zone","crossing","restricted","speed_limit"];
export const clone=value=>JSON.parse(JSON.stringify(value));
export function blank(){
  return {schema_version:"0.2",scenario_id:"my_warehouse",
    simulation:{backend:"mesa",duration_s:120,dt_s:0.1,seed:42,safety_margin_m:0.2,pedestrian_priority:true,interaction_mode:"observe"},
    layout:{width_m:40,height_m:30,grid_m:1,objects:[],zones:[]},
    agents:[],analysis:{near_distance_m:1,min_event_duration_s:0.3}};
}
export function checkDraft(value){
  if(!value||value.schema_version!=="0.2"||!value.layout||!value.simulation||!value.analysis)
    throw Error("이 편집기에서 저장한 작업장 JSON 또는 창고 예제를 불러오세요.");
  if(typeof value.scenario_id!=="string"||!value.scenario_id.trim())
    throw Error("scenario_id는 비어 있지 않은 문자열이어야 합니다.");
  for(const key of ["width_m","height_m","grid_m"])
    if(!Number.isFinite(value.layout[key])||value.layout[key]<=0)
      throw Error("작업장 크기와 격자는 양수여야 합니다.");
  if(value.layout.width_m/value.layout.grid_m>1000||value.layout.height_m/value.layout.grid_m>1000)
    throw Error("편집기의 축별 격자 수는 1,000칸까지 지원합니다.");
  for(const [group,items,kinds] of [
    ["objects",value.layout.objects??[],objectKinds],
    ["zones",value.layout.zones??[],zoneKinds],
    ["agents",value.agents,[...agentKinds,"agv"]]
  ]){
    if(!Array.isArray(items)||items.length>1000)throw Error("요소 목록을 확인하세요.");
    const ids=new Set();
    for(const item of items){
      if(typeof item.id!=="string"||!item.id.trim()||ids.has(item.id)||!kinds.includes(item.kind))
        throw Error("중복 ID 또는 알 수 없는 요소 종류가 있습니다.");
      ids.add(item.id);
      if(group==="agents"){
        if(!Array.isArray(item.waypoints_m)||item.waypoints_m.length<2||
          item.waypoints_m.some(p=>!Array.isArray(p)||p.length!==2||!p.every(Number.isFinite))||
          !Number.isFinite(item.length_m)||item.length_m<=0||!Number.isFinite(item.width_m)||item.width_m<=0)
          throw Error("이동 주체의 위치와 크기를 확인하세요.");
      }else if(!Array.isArray(item.bounds_m)||item.bounds_m.length!==4||!item.bounds_m.every(Number.isFinite))
        throw Error("배치 요소의 bounds_m을 확인하세요.");
    }
  }
  const result=clone(value);
  result.simulation={...blank().simulation,...result.simulation};
  result.analysis={...blank().analysis,...result.analysis};
  if(!["observe","avoid"].includes(result.simulation.interaction_mode))throw Error("주체 간 상호작용 설정을 확인하세요.");
  for(const agent of result.agents){
    agent.start_time_s??=0;
    agent.route_mode="manual";
    for(const key of ["front_overhang_m","rear_overhang_m","load_width_m"])
      if(agent[key]!==undefined&&(!Number.isFinite(agent[key])||agent[key]<0))throw Error("돌출량과 적재물 폭은 0 이상이어야 합니다.");
    const speed=agent.speed_kmh??agent.speed_mps;
    if(!Number.isFinite(speed)||speed<=0||("speed_kmh" in agent&&"speed_mps" in agent))
      throw Error("이동 주체의 속도를 확인하세요.");
  }
  result.layout.objects??=[];result.layout.zones??=[];
  return result;
}
export const collection=(scene,group)=>group==="agents"?scene.agents:scene.layout[group];
export const selectedItem=(scene,selection)=>selection?
  collection(scene,selection.group).find(item=>item.id===selection.id):null;
export const snap=(n,grid)=>Number((Math.round(n/grid)*grid).toFixed(6));
const clamp=(n,min,max)=>Math.max(min,Math.min(max,n));
export function point(scene,x,y,margin=0){
  const {width_m:w,height_m:h,grid_m:g}=scene.layout;
  const low=Math.ceil(margin/g)*g, highX=Math.floor((w-margin)/g)*g,highY=Math.floor((h-margin)/g)*g;
  return [clamp(snap(x,g),low,highX),clamp(snap(y,g),low,highY)];
}
export function add(scene,kind,location){
  if(![...objectKinds,...agentKinds,...zoneKinds].includes(kind))throw Error("추가할 수 없는 요소입니다.");
  const next=clone(scene),group=agentKinds.includes(kind)?"agents":zoneKinds.includes(kind)?"zones":"objects";
  const items=collection(next,group),used=new Set(items.map(i=>i.id));
  let index=1;while(used.has(kind+"-"+index))index++;
  const id=kind+"-"+index;
  if(group==="agents"){
    const [length,width,speed]=kind==="worker"?[0.5,0.5,1.2]:kind==="truck"?[4,1.6,1.5]:[3,1.2,2];
    const margin=0;
    if(next.layout.width_m<2*margin+next.layout.grid_m||next.layout.height_m<2*margin+next.layout.grid_m)
      throw Error("이 이동 주체를 놓기에는 작업장이 너무 작습니다.");
    const start=point(next,...location,margin),goal=[...start];
    items.push({id,kind,length_m:length,width_m:width,speed_mps:speed,start_time_s:0,route_mode:"manual",waypoints_m:[start,goal]});
  }else{
    const grid=next.layout.grid_m;
    const width=Math.min(next.layout.width_m,kind==="wall"?6:group==="zones"?8:4);
    const height=Math.min(next.layout.height_m,kind==="wall"?grid:group==="zones"?4:2);
    const x=clamp(snap(location[0]-width/2,grid),0,next.layout.width_m-width);
    const y=clamp(snap(location[1]-height/2,grid),0,next.layout.height_m-height);
    items.push({id,kind,bounds_m:[x,y,x+width,y+height],
      ...(group==="objects"?{height_m:kind==="rack"?3:2}:{}),
      ...(kind==="door"?{open:true}:{}),...(kind==="speed_limit"?{speed_mps:1}:{} )});
  }
  return {scene:next,selection:{group,id}};
}
export function move(scene,selection,dx,dy){
  const next=clone(scene),item=selectedItem(next,selection);
  if(!item)return next;
  if(selection.group==="agents"){
    const margin=0;
    const pending=item.waypoints_m.every(p=>p[0]===item.waypoints_m[0][0]&&p[1]===item.waypoints_m[0][1]);
    item.waypoints_m[0]=point(next,item.waypoints_m[0][0]+dx,item.waypoints_m[0][1]+dy,margin);
    if(pending)item.waypoints_m=[item.waypoints_m[0],[...item.waypoints_m[0]]];
  }else{
    const [x,y,right,top]=item.bounds_m,w=right-x,h=top-y,g=next.layout.grid_m;
    const nx=clamp(snap(x+dx,g),0,next.layout.width_m-w),ny=clamp(snap(y+dy,g),0,next.layout.height_m-h);
    item.bounds_m=[nx,ny,nx+w,ny+h];
  }
  return next;
}
export function resize(scene,selection,x,y){
  const next=clone(scene),item=selectedItem(next,selection);
  if(!item||selection.group==="agents")return next;
  const [left,bottom]=item.bounds_m,g=next.layout.grid_m;
  item.bounds_m=[left,bottom,clamp(snap(x,g),left+g,next.layout.width_m),clamp(snap(y,g),bottom+g,next.layout.height_m)];
  return next;
}
export function setEndpoint(scene,selection,endpoint,location){
  const next=clone(scene),item=selectedItem(next,selection);
  if(!item||selection.group!=="agents")return next;
  const margin=0;
  const pending=item.waypoints_m.every(p=>p[0]===item.waypoints_m[0][0]&&p[1]===item.waypoints_m[0][1]);
  item.waypoints_m[endpoint==="start"?0:item.waypoints_m.length-1]=point(next,...location,margin);
  if(endpoint==="start"&&pending)item.waypoints_m=[item.waypoints_m[0],[...item.waypoints_m[0]]];
  return next;
}
export function remove(scene,selection){
  const next=clone(scene);
  if(selection) {
    const items=collection(next,selection.group),index=items.findIndex(i=>i.id===selection.id);
    if(index>=0)items.splice(index,1);
  }
  return next;
}
export function createHistory(initial){
  let current=clone(initial),past=[],future=[];
  return {
    get scene(){return current;},get canUndo(){return past.length>0;},get canRedo(){return future.length>0;},
    commit(next){if(JSON.stringify(next)===JSON.stringify(current))return;past.push(current);past=past.slice(-100);current=clone(next);future=[];},
    undo(){if(past.length){future.push(current);current=past.pop();}},
    redo(){if(future.length){past.push(current);current=future.pop();}}
  };
}
