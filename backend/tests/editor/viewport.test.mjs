import assert from "node:assert/strict";
import test from "node:test";
import "../../app/simulation/editor/map-viewport.js";

const {constrain,zoomed}=globalThis.ForksightViewport;
const base={x:-1,y:-1,width:62,height:42};

test("포인터를 기준으로 확대해도 같은 지점의 화면상 비율이 유지된다",()=>{
 const point={x:20,y:15},result=zoomed(base,base,3,point);
 assert.ok(Math.abs((point.x-base.x)/base.width-(point.x-result.x)/result.width)<1e-10);
 assert.ok(Math.abs((point.y-base.y)/base.height-(point.y-result.y)/result.height)<1e-10);
 assert.equal(result.width,base.width/3);
});
test("지도 이동은 작업장 전체 범위 밖으로 벗어나지 않는다",()=>{
 const result=constrain(base,{x:1000,y:-1000,width:10,height:8});
 assert.equal(result.x,51);assert.equal(result.y,-1);
 assert.equal(result.width,10);assert.equal(result.height,8);
});
test("확대 배율은 100~1200%로 제한되고 전체 보기로 복원할 수 있다",()=>{
 const expanded=zoomed(base,base,100);
 assert.equal(expanded.width,base.width/12);
 assert.deepEqual(zoomed(base,expanded,.1),base);
});
test("카메라 연산은 원본 범위나 이전 화면 값을 수정하지 않는다",()=>{
 const before=JSON.stringify(base),view={x:5,y:5,width:20,height:15};
 const previous=JSON.stringify(view);
 zoomed(base,view,4,{x:10,y:10});constrain(base,view);
 assert.equal(JSON.stringify(base),before);assert.equal(JSON.stringify(view),previous);
});


test("추적 중심 이동은 배율을 유지하고 지도 경계에서 멈춘다",()=>{
 const view={x:5,y:5,width:20,height:10};
 const next=globalThis.ForksightViewport.centered(base,view,{x:30,y:20});
 assert.deepEqual(next,{x:20,y:15,width:20,height:10});
 assert.deepEqual(view,{x:5,y:5,width:20,height:10});
 const edge=globalThis.ForksightViewport.centered(base,next,{x:1000,y:-1000});
 assert.equal(edge.x,41);assert.equal(edge.y,-1);assert.equal(edge.width,20);assert.equal(edge.height,10);
});
