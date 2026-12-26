/* B 시안: 전문적인 산업용 평면 심볼. 편집기·오프라인 재생에서 공통 사용한다.
   모든 도형은 입력 점유 영역 안에 그리며 물리 크기와 계산 데이터를 바꾸지 않는다. */
(function(global){
  "use strict";
  const NS="http://www.w3.org/2000/svg";
  const ink="#303b43",steel="#697881",orange="#ee790c",wood="#e8b77c";
  function node(parent,name,attrs,text){
    const el=document.createElementNS(NS,name);
    for(const [key,value] of Object.entries(attrs))el.setAttribute(key,String(value));
    if(text!==undefined)el.textContent=text;
    parent.appendChild(el);return el;
  }
  function draw(parent,item,width,height,options={}){
    if(!(width>0&&height>0))return null;
    const kind=typeof item==="string"?item:item.kind;
    const physicalWidth=options.physicalWidth??width,physicalHeight=options.physicalHeight??height;
    const root=node(parent,"g",{"data-art-kind":kind,"pointer-events":"none"});
    const svg=node(root,"svg",{x:0,y:0,width,height,viewBox:"0 0 100 100",preserveAspectRatio:"none",overflow:"hidden"});
    const rect=(x,y,w,h,fill,extra={})=>node(svg,"rect",{x,y,width:w,height:h,fill,stroke:ink,"stroke-width":1.5,...extra});
    const line=(x1,y1,x2,y2,stroke=ink,sw=1.5,extra={})=>node(svg,"line",{x1,y1,x2,y2,stroke,"stroke-width":sw,...extra});
    const circle=(cx,cy,r,fill,extra={})=>node(svg,"circle",{cx,cy,r,fill,stroke:ink,"stroke-width":1.3,...extra});
    const bolt=(x,y)=>circle(x,y,1.5,"#cbd3d6",{"stroke-width":.7});
    if(kind==="forklift"){
      rect(71,23,27,8,steel,{rx:1});rect(71,68,27,8,steel,{rx:1});
      rect(70,15,8,70,"#46535b");
      for(const x of [10,55]){rect(x,2,15,14,"#263139",{rx:2});rect(x,84,15,14,"#263139",{rx:2});}
      rect(2,10,69,80,orange,{rx:7,"stroke-width":2.2});
      rect(7,16,16,68,"#f79324",{rx:3,"stroke-width":1});
      rect(26,20,37,60,"#293940",{rx:3,"stroke-width":2});
      rect(30,26,28,48,"#536770",{rx:2,"stroke-width":1});
      rect(31,38,12,24,"#26383d",{rx:3});
      line(45,28,45,72,"#9bafb5",1.7);line(49,28,49,72,"#c3d0d3",.7);
      rect(19,12,5,76,"#35434a",{"stroke-width":.7});
      for(const [x,y] of [[8,19],[8,81],[65,18],[65,82]])bolt(x,y);
    }else if(kind==="truck"){
      for(const x of [10,65,83]){rect(x,2,11,12,"#263139",{rx:1.8});rect(x,86,11,12,"#263139",{rx:1.8});}
      rect(2,13,30,74,orange,{rx:4,"stroke-width":2});
      rect(7,22,18,55,"#33464d",{rx:2});
      line(10,26,10,73,"#7c9299",2);
      rect(32,8,66,84,"#56636b",{"stroke-width":2});
      rect(36,13,57,74,wood,{"stroke-width":1});
      for(let x=42;x<93;x+=9)line(x,15,x,85,"#b78953",1);
      line(38,20,91,20,"#f7d3a3",2);line(38,80,91,80,"#be905c",2);
      rect(29,29,5,42,"#35434a",{"stroke-width":.7});
    }else if(kind==="worker"){
      rect(30,80,15,17,"#29363e",{rx:4});rect(55,80,15,17,"#29363e",{rx:4});
      rect(15,45,18,33,"#6d7a81",{rx:8});rect(67,45,18,33,"#6d7a81",{rx:8});
      rect(28,43,44,44,"#c8d44c",{rx:9,"stroke-width":1.8});
      line(38,50,38,82,"#eef3bd",5);line(62,50,62,82,"#eef3bd",5);
      line(30,70,70,70,"#eef3bd",5);
      circle(50,32,28,"#f7c52f",{"stroke-width":1.8});
      node(svg,"ellipse",{cx:50,cy:41,rx:31,ry:7,fill:"#f5ce4e",stroke:ink,"stroke-width":1.1});
      node(svg,"path",{d:"M27 33 C27 0 73 0 73 33",fill:"#f7c52f",stroke:ink,"stroke-width":1.4});
      line(50,5,50,38,"#b98d13",2.5);line(45,7,45,35,"#ffe785",1.5);
    }else if(kind==="rack"){
      rect(1,1,98,98,"#414d55",{"stroke-width":2});
      const cols=Math.max(1,Math.min(20,Math.round(physicalWidth/1.8)));
      const rows=physicalHeight>=1.3?2:1,cw=94/cols,ch=92/rows;
      for(let r=0;r<rows;r++)for(let c=0;c<cols;c++){
        const x=3+c*cw,y=4+r*ch;
        rect(x+1,y+1,cw-2,ch-2,wood,{"stroke-width":.9});
        line(x+cw*.29,y+2,x+cw*.29,y+ch-2,"#b7844e",.9);
        line(x+cw*.34,y+2,x+cw*.34,y+ch-2,"#f9d6a6",.8);
        line(x+2,y+3,x+cw-2,y+3,"#f7d9b1",.8);
      }
      for(let c=1;c<cols;c++)rect(2+c*cw,2,1,96,"#52606a",{"stroke-width":0});
      if(rows===2)rect(2,49,96,2,"#52606a",{"stroke-width":0});
    }else if(kind==="pallet"){
      rect(5,5,90,90,"#987343",{"stroke-width":1.5});
      for(const y of [7,26,45,64,83]){
        rect(2,y,96,12,"#d9ac72",{"stroke-width":1});
        line(5,y+3,94,y+3,"#efcd9e",1.5);
        for(const x of [12,50,88])bolt(x,y+7);
      }
    }else if(kind==="workstation"){
      rect(2,2,96,96,"#89969d",{rx:3,"stroke-width":2});
      rect(7,7,86,86,"#aeb9bf",{rx:2,"stroke-width":1});
      rect(13,13,34,60,"#c0c8cc",{rx:2});rect(53,13,34,60,"#b4bfc4",{rx:2});
      line(44,35,44,48,ink,1.8);line(56,35,56,48,ink,1.8);
      rect(57,79,28,8,"#55656e",{"stroke-width":.8});
      for(let x=60;x<85;x+=4)line(x,80,x,86,"#b9c5ca",1);
      for(const p of [[9,9],[91,9],[9,91],[91,91]])bolt(...p);
    }else if(kind==="conveyor"){
      rect(1,10,98,80,"#48565f",{"stroke-width":2});
      const cols=Math.max(3,Math.min(30,Math.round(physicalWidth/.35)));
      const cw=92/cols;
      for(let i=0;i<cols;i++){
        rect(4+i*cw,18,cw*.76,64,"#c6cfd3",{"stroke-width":.65,rx:.7});
        line(5+i*cw,21,5+i*cw,79,"#eff4f5",.8);
      }
      for(const x of [1,94]){rect(x,9,5,13,"#e9c92a",{"stroke-width":1});rect(x,78,5,13,"#e9c92a",{"stroke-width":1});}
    }else if(kind==="wall"){
      rect(0,0,100,100,"#3a444c",{"stroke-width":1.8});
      rect(5,10,90,80,"#49555e",{"stroke-width":.5});
      line(6,14,94,14,"#73818a",1.3);
    }else if(kind==="column"){
      rect(2,2,96,96,"#586771",{rx:2,"stroke-width":2});
      rect(12,12,76,76,"#7f8c95",{"stroke-width":1});
      for(const p of [[8,8],[92,8],[8,92],[92,92]])bolt(...p);
    }else if(kind==="door"){
      const open=item.open??item.passable??false;
      rect(0,0,100,100,open?"#f5f8f9":"#83939b",{"stroke-width":1});
      if(open){
        node(svg,"path",{d:"M8 91 A82 82 0 0 1 90 9",fill:"none",stroke:"#7f8e98","stroke-width":1.3,"stroke-dasharray":"4 3"});
        line(8,91,88,13,ink,4);
        circle(8,91,3,"#6d7c84");
      }else{
        rect(8,8,84,84,"#9eabb2",{"stroke-width":1.7});
        line(75,43,75,57,ink,2);
      }
    }else if(kind==="vehicle_lane"){
      rect(0,0,100,100,"#c6cdd1",{stroke:"none"});
      const horizontal=physicalWidth>=physicalHeight;
      const extent=horizontal?physicalWidth:physicalHeight,dash=Math.min(12,100/Math.max(1,extent));
      line(horizontal?3:50,horizontal?50:3,horizontal?97:50,horizontal?50:97,"#fff",1.6,{"stroke-dasharray":dash+" "+dash});
      const ratio=horizontal?width/physicalWidth:height/physicalHeight;
      const size=Math.min(Math.min(physicalWidth,physicalHeight)*.35,1.6)*ratio;
      for(const p of [.25,.75]){
        const g=node(root,"g",{transform:"translate("+(horizontal?width*p:width*.7)+" "+(horizontal?height*.7:height*p)+") rotate("+(horizontal?0:-90)+")"});
        node(g,"path",{d:"M"+(-size/2)+" 0 H"+(size/2)+" M"+(size*.1)+" "+(-size*.32)+" L"+(size/2)+" 0 L"+(size*.1)+" "+(size*.32),fill:"none",stroke:"#fff","stroke-width":Math.max(size*.13,.01),"stroke-linecap":"round","stroke-linejoin":"round"});
      }
    }else if(kind==="pedestrian_zone"){
      rect(0,0,100,100,"#7bca7c",{stroke:"#439a57","stroke-width":1.5});
      if(physicalWidth>=physicalHeight){line(0,6,100,6,"#d8f0d9",2);line(0,94,100,94,"#d8f0d9",2);}
      else{line(6,0,6,100,"#d8f0d9",2);line(94,0,94,100,"#d8f0d9",2);}
    }else if(kind==="crossing"){
      rect(0,0,100,100,"#dbe7dc",{opacity:.55,stroke:"#729578","stroke-width":1,"stroke-dasharray":"3 3"});
      const span=Math.min(3.5,Math.min(physicalWidth,physicalHeight)*.85);
      const sw=width*span/physicalWidth,sh=height*span/physicalHeight;
      for(let i=0;i<6;i++)node(root,"rect",{
        x:(width-sw)/2+i*sw/6,y:(height-sh)/2,width:sw/12,height:sh,
        fill:"#fff",stroke:"#c4d0c5","stroke-width":Math.min(sw,sh)*.008,
      });
    }else if(kind==="restricted"){
      rect(0,0,100,100,"#fae5df",{opacity:.65,stroke:"#be6553","stroke-width":1.3,"stroke-dasharray":"3 2"});
      for(let x=-100;x<200;x+=14)line(x,100,x+100,0,"#dba99c",1.2);
    }else if(kind==="speed_limit"){
      rect(0,0,100,100,"#fff0d9",{opacity:.65,stroke:"#cb9d5b","stroke-width":1,"stroke-dasharray":"3 2"});
      const r=Math.min(width,height)*.23,cx=width*.5,cy=height*.5;
      node(root,"circle",{cx,cy,r,fill:"white",stroke:"#c94c35","stroke-width":r*.14});
      const speed=typeof item==="string"?10:Math.round((item.speed_kmh??((item.speed_mps??(10/3.6))*3.6))*10)/10;
      node(root,"text",{x:cx,y:cy+r*.12,"font-family":"system-ui,sans-serif","font-size":String(speed).length>3?r*.8:r,"font-weight":700,"text-anchor":"middle",fill:ink},String(speed));
      node(root,"text",{x:cx,y:cy+r*.72,"font-family":"system-ui,sans-serif","font-size":r*.4,"text-anchor":"middle",fill:ink},"km/h");
    }else{
      rect(4,4,92,92,"#9aacb4",{rx:5,"stroke-width":1.5});
      rect(20,20,60,60,"#647a84",{rx:4});
    }
    return root;
  }
  function icon(kind){
    const el=document.createElementNS(NS,"svg");
    el.setAttribute("viewBox","0 0 56 36");el.setAttribute("aria-hidden","true");
    el.setAttribute("class","element-icon");el.style.pointerEvents="none";
    const worker=kind==="worker",width=worker?24:48,height=worker?30:24;
    const g=node(el,"g",{transform:"translate("+(56-width)/2+" "+(36-height)/2+")"});
    draw(g,kind,width,height,{physicalWidth:worker?.5:4,physicalHeight:worker?.5:2});
    return el;
  }
  function displayId(item){
    const match=item.id.match(/^(forklift|worker|truck)-(\d+)$/);
    return match?({forklift:"F",worker:"W",truck:"T"}[match[1]]+match[2]):item.id;
  }
  global.ForksightArt={draw,icon,displayId,version:"professional-b-1"};
})(globalThis);
