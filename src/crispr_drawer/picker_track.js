/* ECharts custom graphics use target-local, zero-based boundary coordinates. */
window.crisprTrack = {
  box(p, a, start, end) {
    const left = a.coord([start, a.value(2)]), right = a.coord([end, a.value(2)]);
    const x = Math.max(p.coordSys.x, left[0]);
    const endX = Math.min(p.coordSys.x + p.coordSys.width, right[0]);
    if (endX <= x) return null;
    return {x, y: left[1] - 7, width: endX - x, height: 14};
  },
  guide(p, a) {
    const t = window.crisprTrack, body = t.box(p,a,a.value(0),a.value(1));
    if (!body) return;
    const pam = t.box(p,a,a.value(3),a.value(4));
    const children = [{type:'rect', shape:body, style:{fill:a.value(5)==='+'?'#2563a6':'#8e44ad'}}];
    if (pam) children.push({type:'rect', shape:pam, style:{fill:'#e6a029',stroke:'#734b00'}});
    const rank=String(a.value(6)), showRank=body.width>=rank.length*7+28;
    if (body.width > 25) children.push({type:'text', style:{
      x:body.x+body.width/2+(showRank?(rank.length*7+6)/2:0),y:body.y+7,
      text:a.value(5)==='+'?'→':'←', fill:'white', align:'center',verticalAlign:'middle'}});
    if (showRank) children.push({type:'text',style:{
      x:body.x+body.width/2-7,y:body.y+7,text:rank,font:'12px monospace',
      fill:'white',align:'center',verticalAlign:'middle'}});
    return {type:'group',children};
  },
  outline(p,a) {
    const shape=window.crisprTrack.box(p,a,a.value(0),a.value(1));
    if (shape) return {type:'rect',shape:{...shape,y:shape.y-3,height:20},
      style:{fill:'transparent',stroke:'#111827',lineWidth:3}};
  },
  annotation(p,a) {
    const shape=window.crisprTrack.box(p,a,a.value(0),a.value(1));
    if(shape) return {type:'rect',shape,style:{fill:'#64748b',stroke:'#334155'}};
  },
  letters(p,a,sequence) {
    const origin=a.coord([0,0]), width=Math.abs(a.size([1,0])[0]);
    // An empty group retains its old children in ECharts; omit it to remove them.
    if (width < 12) return;
    const start=Math.max(0,Math.floor((p.coordSys.x-origin[0])/width)-1);
    const end=Math.min(sequence.length,Math.ceil((p.coordSys.x+p.coordSys.width-origin[0])/width)+1);
    const children=[];
    for(let i=start;i<end;i++) {
      const point=a.coord([i+0.5,0]);
      if(point[0]<p.coordSys.x || point[0]>p.coordSys.x+p.coordSys.width) continue;
      children.push({type:'text',style:{x:point[0],y:point[1],text:sequence[i],
        font:'14px monospace',fill:'#172554',align:'center',verticalAlign:'middle'}});
    }
    return {type:'group',children};
  },
};
