"""Copy room contours and page setup without copying electrical objects."""
import copy
import math
from types import SimpleNamespace

from fastapi import APIRouter,Depends,HTTPException
from pydantic import BaseModel,Field
from sqlalchemy import select

from .db import session
from .models import Element,Layer,Page,Project,Room

router=APIRouter()


class RoomTransfer(BaseModel):
    source_page_id:int=Field(gt=0)
    target_page_ids:list[int]=Field(min_length=1,max_length=500)
    room_ids:list[int]|None=Field(default=None,max_length=5000)
    copy_rooms:bool=True
    copy_calibration:bool=True
    copy_display:bool=True
    replace_matching:bool=False


@router.post('/api/projects/{pid}/rooms/transfer')
def transfer_rooms(pid:int,body:RoomTransfer,db=Depends(session)):
    from .main import (require,validate_room,RoomInput,remember_elements,
        reassign_page_rooms,recalculate_page_lines,geometry_points,geometry_length_m)
    require(db,Project,pid)
    pages={page.id:page for page in db.scalars(select(Page).where(Page.project_id==pid))}
    targets=list(dict.fromkeys(body.target_page_ids))
    if body.source_page_id not in pages or any(key not in pages for key in targets):
        raise HTTPException(422,'Выберите листы текущего проекта')
    if body.source_page_id in targets:raise HTTPException(422,'Исходный лист не может быть листом назначения')
    if not any((body.copy_rooms,body.copy_calibration,body.copy_display)):
        raise HTTPException(422,'Выберите данные для переноса')
    source=pages[body.source_page_id]
    rooms=list(db.scalars(select(Room).where(Room.project_id==pid).order_by(Room.id)))
    selected=[room for room in rooms if room.page_id==source.id and len(room.polygon or [])>=3]
    if body.room_ids is not None:
        ids=set(body.room_ids)
        if not ids.issubset({room.id for room in selected}):raise HTTPException(422,'Выберите помещения исходного листа')
        selected=[room for room in selected if room.id in ids]
    elements=list(db.scalars(select(Element).where(Element.page_id.in_(targets))))
    locked={layer.id for layer in db.scalars(select(Layer).where(Layer.project_id==pid,Layer.locked.is_(True)))}
    updates=[];room_updates=[];skipped=0;affected=set()
    for key in targets:
        page=pages[key];values={}
        if body.copy_calibration and source.meters_per_point:
            if not math.isclose(source.width/source.height,page.width/page.height,rel_tol=.005):
                raise HTTPException(422,'У листов разные пропорции. Отключите перенос калибровки и задайте масштаб целевого листа отдельно.')
            # Normalized contours on a uniformly resized PDF keep physical lengths.
            values['meters_per_point']=source.meters_per_point*source.width/page.width
        if body.copy_display:
            values.update({field:getattr(source,field) for field in ('opacity','offset_x','offset_y','scale')})
        values={field:value for field,value in values.items() if getattr(page,field)!=value}
        if values:updates.append((page,values))
        if 'meters_per_point' in values:
            affected.add(key)
            calibrated=SimpleNamespace(width=page.width,height=page.height,meters_per_point=values['meters_per_point'])
            for item in elements:
                if item.page_id==key and geometry_length_m(calibrated,geometry_points(item.geometry or {}))>1_000_000:
                    raise HTTPException(422,'Длина линии после переноса масштаба превышает 1 000 000 м')
        used=set()
        for room in selected if body.copy_rooms else []:
            matching=[item for item in rooms if item.page_id==key and item.name.strip().casefold()==room.name.strip().casefold() and item.id not in used]
            exact=next((item for item in matching if item.polygon==room.polygon and item.wet==room.wet),None)
            if exact:
                used.add(exact.id);skipped+=1;continue
            if matching and not body.replace_matching:
                skipped+=1;continue
            current=matching[0] if matching else None
            if current:used.add(current.id)
            spec=validate_room(db,pid,RoomInput(name=room.name,wet=room.wet,page_id=key,polygon=copy.deepcopy(room.polygon)))
            room_updates.append((current,spec));affected.add(key)
    if any(item.page_id in affected and item.layer_id in locked for item in elements):
        raise HTTPException(409,'На целевом листе есть объекты заблокированного слоя. Разблокируйте слой перед переносом помещений или масштаба.')
    if room_updates or updates:
        remember_elements(db,pid)
        for page,values in updates:
            for field,value in values.items():setattr(page,field,value)
        for current,spec in room_updates:
            if current:
                for field,value in spec.items():setattr(current,field,value)
            else:db.add(Room(project_id=pid,**spec))
        db.flush()
        for key in affected:
            if body.copy_rooms:reassign_page_rooms(db,pid,key)
            if body.copy_calibration:recalculate_page_lines(db,pages[key])
        db.commit()
    return {'target_page_ids':targets,'copied_rooms':len(room_updates),'skipped_rooms':skipped,
        'calibration_copied':bool(body.copy_calibration and source.meters_per_point),'changed':bool(room_updates or updates)}
