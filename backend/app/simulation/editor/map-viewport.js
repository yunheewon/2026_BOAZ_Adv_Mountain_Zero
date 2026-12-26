/* 화면 좌표만 다루는 공통 지도 카메라. 배치·시뮬레이션 데이터는 수정하지 않는다. */
(function(global){
  "use strict";
  const clamp=(v,min,max)=>Math.max(min,Math.min(max,v));
  function constrain(base,view){
    const width=Math.min(view.width,base.width),height=Math.min(view.height,base.height);
    return {x:clamp(view.x,base.x,base.x+base.width-width),
      y:clamp(view.y,base.y,base.y+base.height-height),width,height};
  }
  function zoomed(base,current,zoom,anchor){
    const level=clamp(zoom,1,12),width=base.width/level,height=base.height/level;
    const point=anchor??{x:current.x+current.width/2,y:current.y+current.height/2};
    const rx=(point.x-current.x)/current.width,ry=(point.y-current.y)/current.height;
    return constrain(base,{x:point.x-rx*width,y:point.y-ry*height,width,height});
  }
  function centered(base,current,point){
    return constrain(base,{...current,x:point.x-current.width/2,y:point.y-current.height/2});
  }
  function create(svg,{base,onChange=()=>{},onInteract=()=>{}}){
    let bounds={x:base[0],y:base[1],width:base[2],height:base[3]};
    let view={...bounds},hand=false,space=false,pan=null;
    function update(){
      svg.setAttribute("viewBox",[view.x,view.y,view.width,view.height].join(" "));
      svg.dataset.pan=String(hand||space);svg.dataset.panning=String(Boolean(pan));
      onChange({zoom:bounds.width/view.width,hand,view:{...view}});
    }
    function coordinate(event,matrix=svg.getScreenCTM().inverse()){
      return new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix);
    }
    function zoomTo(level,anchor){view=zoomed(bounds,view,level,anchor);update();}
    const api={
      get zoom(){return bounds.width/view.width;},
      get view(){return {...view};},
      setBounds(next){
        const updated={x:next[0],y:next[1],width:next[2],height:next[3]};
        if(Object.keys(bounds).some(k=>bounds[k]!==updated[k])){
          bounds=updated;view={...bounds};hand=false;update();
        }
      },
      zoomIn(){zoomTo(api.zoom*1.5);},
      zoomOut(){zoomTo(api.zoom/1.5);},
      fit(){view={...bounds};hand=false;update();},
      toggleHand(){hand=!hand;update();},
      centerOn(point){view=centered(bounds,view,point);update();},
      focus(rect){
        const padding=Math.max(Math.max(rect.width,rect.height)*.5,bounds.width*.02);
        const level=clamp(Math.min(bounds.width/(rect.width+padding*2),bounds.height/(rect.height+padding*2)),1,12);
        const width=bounds.width/level,height=bounds.height/level;
        view=constrain(bounds,{x:rect.x+rect.width/2-width/2,
          y:rect.y+rect.height/2-height/2,width,height});update();
      }
    };
    svg.addEventListener("wheel",event=>{
      if(event.ctrlKey||event.metaKey)return;
      event.preventDefault();
      if(event.buttons||pan)return;
      const delta=event.deltaY*(event.deltaMode===1?16:event.deltaMode===2?200:1);
      zoomTo(api.zoom*Math.exp(-clamp(delta,-300,300)*.002),coordinate(event));
    },{passive:false});
    svg.addEventListener("pointerdown",event=>{
      if(!(event.button===1||(event.button===0&&(hand||space)))||pan)return;
      onInteract("pan");
      event.preventDefault();event.stopImmediatePropagation();
      const matrix=svg.getScreenCTM().inverse();
      pan={id:event.pointerId,start:coordinate(event,matrix),view:{...view},matrix};
      svg.setPointerCapture(event.pointerId);update();
    },true);
    svg.addEventListener("pointermove",event=>{
      if(!pan||pan.id!==event.pointerId)return;
      event.preventDefault();event.stopImmediatePropagation();
      const point=coordinate(event,pan.matrix);
      view=constrain(bounds,{...pan.view,x:pan.view.x-(point.x-pan.start.x),
        y:pan.view.y-(point.y-pan.start.y)});update();
    },true);
    function end(event){
      if(!pan||pan.id!==event.pointerId)return;
      event.preventDefault();event.stopImmediatePropagation();pan=null;
      if(svg.hasPointerCapture(event.pointerId))svg.releasePointerCapture(event.pointerId);update();
    }
    svg.addEventListener("pointerup",end,true);svg.addEventListener("pointercancel",end,true);
    svg.addEventListener("lostpointercapture",()=>{if(pan){pan=null;update();}});
    // 편집기 포커스가 입력창에 있을 때는 텍스트 입력을 방해하지 않는다.
    window.addEventListener("keydown",event=>{
      if(event.target.matches?.("input,textarea,select")||event.target.isContentEditable)return;
      if(event.code==="Space"&&!event.ctrlKey&&!event.metaKey&&(svg.matches(":hover")||event.target===svg)){
        event.preventDefault();space=true;update();
      }
    });
    window.addEventListener("keyup",event=>{if(event.code==="Space"){space=false;update();}});
    window.addEventListener("blur",()=>{space=false;update();});
    svg.addEventListener("keydown",event=>{
      if(event.ctrlKey||event.metaKey||event.altKey)return;
      if(event.key==="+"||event.key==="="){event.preventDefault();api.zoomIn();}
      if(event.key==="-"){event.preventDefault();api.zoomOut();}
      if(event.key==="0"){event.preventDefault();api.fit();}
    });
    update();return api;
  }
  global.ForksightViewport={create,constrain,zoomed,centered};
})(globalThis);
