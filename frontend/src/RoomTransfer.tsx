import {useEffect,useRef,useState} from 'react';
import SearchSelect from './SearchSelect';
import {errorMessage} from './errors';
import {ToolButton} from './ToolRail';
import type {Project} from './App';
import './RoomTransfer.css';

export type RoomTransferBody={source_page_id:number;target_page_ids:number[];room_ids:number[];copy_rooms:boolean;copy_calibration:boolean;copy_display:boolean;replace_matching:boolean};
export type RoomTransferResult={copied_rooms:number;skipped_rooms:number;changed:boolean;calibration_copied:boolean;target_page_ids:number[]};

export default function RoomTransfer({project,pageId,disabled,onBusyChange,onTransfer}:{project:Project;pageId:number|null;disabled:boolean;onBusyChange:(value:boolean)=>void;onTransfer:(body:RoomTransferBody)=>Promise<RoomTransferResult>}){
  const [open,setOpen]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState(''),[message,setMessage]=useState('');
  const [source,setSource]=useState(0),[targets,setTargets]=useState<ReadonlySet<number>>(new Set()),[selected,setSelected]=useState<ReadonlySet<number>>(new Set());
  const [rooms,setRooms]=useState(true),[calibration,setCalibration]=useState(true),[display,setDisplay]=useState(true),[replace,setReplace]=useState(false);
  const modal=useRef<HTMLDivElement>(null);
  const contours=project.rooms.filter(room=>room.page_id===source&&room.polygon&&room.polygon.length>=3),page=project.pages.find(item=>item.id===source);
  function chooseSource(id:number){setSource(id);setSelected(new Set(project.rooms.filter(room=>room.page_id===id&&room.polygon&&room.polygon.length>=3).map(room=>room.id)));setCalibration(Boolean(project.pages.find(page=>page.id===id)?.meters_per_point));setTargets(current=>new Set([...current].filter(key=>key!==id)));}
  function show(){const id=project.rooms.some(room=>room.page_id===pageId&&room.polygon)?pageId:project.rooms.find(room=>room.page_id&&room.polygon)?.page_id??pageId;chooseSource(id??project.pages[0]?.id??0);setTargets(new Set(pageId&&pageId!==id?[pageId]:[]));setError('');setOpen(true);}
  useEffect(()=>{
    if(!open)return;
    const previous=document.activeElement as HTMLElement|null,frame=requestAnimationFrame(()=>modal.current?.querySelector<HTMLElement>('select,input,button')?.focus());
    return()=>{cancelAnimationFrame(frame);previous?.focus();};
  },[open]);
  async function submit(){
    setBusy(true);onBusyChange(true);setError('');setMessage('');
    try{
      const result=await onTransfer({source_page_id:source,target_page_ids:[...targets],room_ids:[...selected],copy_rooms:rooms,copy_calibration:calibration,copy_display:display,replace_matching:replace});
      setMessage('Перенесено контуров: '+result.copied_rooms+'. Уже существующих пропущено: '+result.skipped_rooms+'.'+(result.calibration_copied?' Калибровка перенесена.':'')+' Ctrl+Z на плане — отменить.');setOpen(false);
    }catch(error){setError(errorMessage(error,'Не удалось перенести помещения'));}
    finally{setBusy(false);onBusyChange(false);}
  }
  return <div className="room-transfer-tools"><ToolButton icon="room" disabled={disabled||busy||project.pages.length<2} onClick={show}>Перенести помещения на листы…</ToolButton>
    {message&&<p role="status" className="hint">{message}</p>}
    {open&&<div ref={modal} role="dialog" aria-modal="true" aria-label="Перенос помещений между листами" className="modal-backdrop" onKeyDown={event=>{
      if(event.key==='Escape'&&!busy&&!event.defaultPrevented&&!(event.target as HTMLElement)?.closest('[data-search-popup]')){event.preventDefault();event.stopPropagation();setOpen(false);}
      if(event.key==='Tab'){const nodes=[...event.currentTarget.querySelectorAll<HTMLElement>('input:not([disabled]),select:not([disabled]),button:not([disabled])')].filter(node=>node.getClientRects().length);if(event.shiftKey&&document.activeElement===nodes[0]){event.preventDefault();nodes.at(-1)?.focus();}else if(!event.shiftKey&&document.activeElement===nodes.at(-1)){event.preventDefault();nodes[0]?.focus();}}
    }}><section className="catalog-modal room-transfer-modal"><h2>Перенести помещения и настройки листа</h2><p>Выберите готовый лист и листы с тем же планом. При одинаковых названиях помещения разных листов объединяются в КП.</p>
      <label>Исходный лист<SearchSelect aria-label="Исходный лист помещений" value={source} disabled={busy} onChange={event=>chooseSource(Number(event.target.value))}>{project.pages.map(item=><option key={item.id} value={item.id}>{item.name||'Лист '+item.number} · контуров: {project.rooms.filter(room=>room.page_id===item.id&&room.polygon).length}</option>)}</SearchSelect></label>
      <div className="room-transfer-columns"><fieldset><legend>Листы назначения</legend>{project.pages.filter(item=>item.id!==source).map(item=><label key={item.id}><input type="checkbox" aria-label={'Перенести на лист '+item.number} disabled={busy} checked={targets.has(item.id)} onChange={event=>setTargets(current=>{const next=new Set(current);if(event.target.checked)next.add(item.id);else next.delete(item.id);return next;})}/>{item.name||'Лист '+item.number}{item.id===pageId?' · текущий':''}</label>)}</fieldset>
        <fieldset><legend>Контуры помещений</legend><label><input type="checkbox" disabled={busy||!contours.length} checked={Boolean(contours.length)&&selected.size===contours.length} onChange={event=>setSelected(new Set(event.target.checked?contours.map(room=>room.id):[]))}/>Все помещения исходного листа</label>{contours.map(room=><label key={room.id}><input type="checkbox" aria-label={'Перенести помещение '+room.name} disabled={busy} checked={selected.has(room.id)} onChange={event=>setSelected(current=>{const next=new Set(current);if(event.target.checked)next.add(room.id);else next.delete(room.id);return next;})}/>{room.name}{room.wet?' · влажная зона':''}</label>)}{!contours.length&&<p>На листе пока нет контуров помещений.</p>}</fieldset></div>
      <fieldset><legend>Данные для переноса</legend><label><input type="checkbox" disabled={busy} checked={rooms} onChange={event=>setRooms(event.target.checked)}/>Контуры, названия и влажные зоны</label><label><input type="checkbox" disabled={busy||!page?.meters_per_point} checked={calibration} onChange={event=>setCalibration(event.target.checked)}/>Калибровка масштаба, мм{!page?.meters_per_point?' · не задана на исходном листе':''}</label><label><input type="checkbox" disabled={busy} checked={display} onChange={event=>setDisplay(event.target.checked)}/>Масштаб просмотра и оформление листа</label><label><input type="checkbox" disabled={busy||!rooms} checked={replace} onChange={event=>setReplace(event.target.checked)}/>Заменить одноимённые контуры на выбранных листах</label><small>Без замены существующие одноимённые помещения сохранятся. Объекты не копируются.</small></fieldset>
      {error&&<p role="alert" className="catalog-error">{error}</p>}<div className="modal-actions"><button type="button" disabled={busy} onClick={()=>setOpen(false)}>Отмена</button><button type="button" disabled={busy||!targets.size||!((rooms&&selected.size)||calibration||display)} onClick={()=>void submit()}>{busy?'Перенос…':'Перенести на выбранные листы'}</button></div>
    </section></div>}
  </div>;
}
