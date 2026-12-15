export const roomName=(value:string)=>value.trim()==='Без помещения'?'':value.trim();
type GroupLine={id:string;room:string;room_group_only?:boolean;source_key:string;overrides?:string[]};
export function renameRoomGroup<T extends GroupLine>(lines:T[],aliases:Record<string,string>,from:string,to:string){
  const source=roomName(from),target=roomName(to),next={...aliases};
  for(const [key,name] of Object.entries(next))if(name===source)next[key]=target;
  next[source]=target;
  // Flatten aliases: merging a group back into a previous name must not cycle.
  delete next[target];
  return {room_aliases:next,lines:lines.map(line=>roomName(line.room)===source?{...line,room:target,room_group_only:true,overrides:line.source_key?[...new Set([...(line.overrides??[]),'room'])]:line.overrides}:line)};
}
export function putRowsInRoom<T extends GroupLine>(lines:T[],ids:ReadonlySet<string>,room:string):T[]{
  return lines.map(line=>ids.has(line.id)?{...line,room:roomName(room),room_group_only:true,overrides:line.source_key?[...new Set([...(line.overrides??[]),'room'])]:line.overrides}:line);
}
