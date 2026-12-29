import assert from "node:assert/strict";
import test from "node:test";
import {blank,add,move,resize,setEndpoint,remove,createHistory,checkDraft} from "../../app/simulation/editor/model.js";

test("배치 후 이동·크기 변경은 엔진 bounds_m에 반영되고 원본은 유지된다",()=>{
 const original=blank(),created=add(original,"rack",[10,10]);
 const moved=move(created.scene,created.selection,3.4,-2.2);
 assert.deepEqual(moved.layout.objects[0].bounds_m,[11,7,15,9]);
 assert.equal(original.layout.objects.length,0);
 assert.deepEqual(created.scene.layout.objects[0].bounds_m,[8,9,12,11]);
 assert.deepEqual(resize(moved,created.selection,18,14).layout.objects[0].bounds_m,[11,7,18,14]);
});
test("출발점 이동과 목적지 지정은 서로 독립적이며 격자에 맞는다",()=>{
 const created=add(blank(),"forklift",[10,10]);
 assert.deepEqual(created.scene.agents[0].waypoints_m,[[10,10],[10,10]]);
 assert.deepEqual(move(created.scene,created.selection,2.2,3.4).agents[0].waypoints_m,[[12,13],[12,13]]);
 const configured=setEndpoint(created.scene,created.selection,"goal",[16,10]);
 const moved=move(configured,created.selection,2.2,3.4);
 assert.deepEqual(moved.agents[0].waypoints_m,[[12,13],[16,10]]);
 const goal=setEndpoint(moved,created.selection,"goal",[25.3,15.2]);
 assert.deepEqual(goal.agents[0].waypoints_m,[[12,13],[25,15]]);
});
test("이동·크기 변경은 작업장 경계를 넘지 않는다",()=>{
 const created=add(blank(),"wall",[38,29]);
 const moved=move(created.scene,created.selection,100,100);
 const bounds=moved.layout.objects[0].bounds_m;
 assert.equal(bounds[2],40);assert.equal(bounds[3],30);
 const resized=resize(moved,created.selection,999,999).layout.objects[0].bounds_m;
 assert.equal(resized[2],40);assert.equal(resized[3],30);
});
test("취소·다시 실행·삭제로 배치를 잃지 않는다",()=>{
 const history=createHistory(blank()),created=add(history.scene,"worker",[10,10]);
 history.commit(created.scene);history.commit(remove(history.scene,created.selection));
 assert.equal(history.scene.agents.length,0);
 history.undo();assert.equal(history.scene.agents.length,1);
 history.undo();assert.equal(history.scene.agents.length,0);
 history.redo();assert.equal(history.scene.agents.length,1);
 history.commit(add(history.scene,"rack",[5,5]).scene);
 assert.equal(history.canRedo,false);
});
test("추가 요소 ID는 고유하며 JSON 왕복 시 계약이 유지된다",()=>{
 let current=blank();
 for(let i=0;i<3;i++)current=add(current,"rack",[5+i*5,5]).scene;
 assert.equal(new Set(current.layout.objects.map(i=>i.id)).size,3);
 assert.deepEqual(checkDraft(JSON.parse(JSON.stringify(current))),current);
});
test("모든 팔레트 요소가 올바른 엔진 분류로 추가된다",()=>{
 const objects=["wall","column","rack","pallet","workstation","conveyor","door"];
 const zones=["vehicle_lane","pedestrian_zone","crossing","restricted","speed_limit"];
 for(const kind of objects)assert.equal(add(blank(),kind,[10,10]).scene.layout.objects[0].kind,kind);
 for(const kind of zones)assert.equal(add(blank(),kind,[10,10]).scene.layout.zones[0].kind,kind);
 for(const kind of ["forklift","worker","truck"])assert.equal(add(blank(),kind,[10,10]).scene.agents[0].kind,kind);
});
test("잘못된 JSON과 중복 ID는 불러오지 않는다",()=>{
 assert.throws(()=>checkDraft({schema_version:"0.1"}));
 const created=add(blank(),"rack",[10,10]).scene;
 created.layout.objects.push({...created.layout.objects[0]});
 assert.throws(()=>checkDraft(created));
});
