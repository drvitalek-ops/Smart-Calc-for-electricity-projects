from copy import deepcopy
from decimal import Decimal

from test_workflow import client,setup


def ok(response):
    assert response.is_success,response.text
    return response.json()


def prepared(client):
    pid,body=setup(client);path=f'/api/projects/{pid}'
    pages=ok(client.get(path))['pages'];source,target=pages
    room=ok(client.post(path+'/rooms',json={'name':'Гостиная','wet':True,'page_id':source['id'],
        'polygon':[{'x':.1,'y':.1},{'x':.5,'y':.1},{'x':.5,'y':.5},{'x':.1,'y':.5}]}))
    for page,length in [(source,5),(target,10)]:
        ok(client.post(f'/api/pages/{page["id"]}/calibrate',json={'x1':.1,'y1':.1,'x2':.5,'y2':.1,'real_length_mm':length*1000}))
    ok(client.patch(f'/api/pages/{source["id"]}',json={'opacity':.65,'offset_x':.12,'offset_y':.08,'scale':1.2}))
    items=[]
    for page in pages:
        items.append(ok(client.post(path+'/elements',json={**body,'page_id':page['id'],'room_id':None,'x':.2,'y':.2,
            'geometry':{'points':[{'x':.2,'y':.2},{'x':.3,'y':.2}]},'parameters':{'ip':67}})))
    return pid,body,source,target,room,items


def test_transfer_contours_calibration_lengths_and_one_undo(client):
    pid,body,source,target,room,items=prepared(client);path=f'/api/projects/{pid}'
    before=ok(client.get(path));q=ok(client.get(path+'/quotation'))
    for line in q['lines']:line.update(unit_price='100',discount='10')
    q=ok(client.put(path+'/quotation',json=q))
    q=ok(client.post(path+'/quotation/room-layout',json={'revision':q['revision'],'layout':'rooms'}))
    result=ok(client.post(path+'/rooms/transfer',json={'source_page_id':source['id'],'target_page_ids':[target['id']]}))
    assert result['copied_rooms']==1 and result['calibration_copied']
    after=ok(client.get(path));copied=next(r for r in after['rooms'] if r['page_id']==target['id'])
    assert copied['name']==room['name'] and copied['polygon']==room['polygon'] and copied['wet']
    assert copied['id']!=room['id']
    target_page=next(p for p in after['pages'] if p['id']==target['id'])
    source_page=next(p for p in after['pages'] if p['id']==source['id'])
    assert all(target_page[key]==source_page[key] for key in ('meters_per_point','opacity','offset_x','offset_y','scale'))
    target_item=next(e for e in after['elements'] if e['page_id']==target['id'])
    assert target_item['room_id']==copied['id'] and target_item['parameters']['length']==1.25
    assert all((e['x'],e['y'],e['geometry'])==(old['x'],old['y'],old['geometry']) for e,old in zip(after['elements'],before['elements']))
    q=ok(client.get(path+'/quotation'))
    assert len(q['lines'])==1 and q['lines'][0]['room']=='Гостиная' and Decimal(q['lines'][0]['quantity'])==Decimal('2.5')
    assert q['partner']['totals']['RUB']['total']=='225.00'
    q=ok(client.put(path+'/quotation',json=q))
    # Repeating the operation never duplicates a contour or adds an undo step.
    again=ok(client.post(path+'/rooms/transfer',json={'source_page_id':source['id'],'target_page_ids':[target['id']]}))
    assert not again['changed'] and again['copied_rooms']==0
    ok(client.post(path+'/elements/undo'));restored=ok(client.get(path))
    assert restored['rooms']==before['rooms'] and restored['pages']==before['pages'] and restored['elements']==before['elements']
    restored_quote=ok(client.get(path+'/quotation'))
    assert {line['room'] for line in restored_quote['lines']}=={'Гостиная','Без помещения'}
    assert restored_quote['partner']['totals']['RUB']['total']=='337.50'


def test_invalid_or_locked_target_cannot_partially_copy(client):
    pid,body,source,target,room,items=prepared(client);path=f'/api/projects/{pid}'
    before=ok(client.get(path));history=before['history']
    for targets in [[source['id']],[target['id'],999999]]:
        response=client.post(path+'/rooms/transfer',json={'source_page_id':source['id'],'target_page_ids':targets})
        assert response.status_code==422 and ok(client.get(path))==before
    ok(client.patch(f'/api/layers/{body["layer_id"]}',json={'locked':True}));before=ok(client.get(path))
    response=client.post(path+'/rooms/transfer',json={'source_page_id':source['id'],'target_page_ids':[target['id']]})
    assert response.status_code==409 and 'заблокированного' in response.text
    assert ok(client.get(path))==before


def test_room_aliases_survive_distribution_refresh_and_backup_without_moving_plan(client):
    pid,body,source,target,room,items=prepared(client);path=f'/api/projects/{pid}'
    ok(client.post(path+'/rooms/transfer',json={'source_page_id':source['id'],'target_page_ids':[target['id']]}))
    q=ok(client.get(path+'/quotation'));q=ok(client.post(path+'/quotation/room-layout',json={'revision':q['revision'],'layout':'rooms'}))
    before=ok(client.get(path));q['room_aliases']={'Гостиная':'Общая зона'}
    for line in q['lines']:line.update(room='Общая зона',room_group_only=True,overrides=['room'])
    q['apply_to_plan']=True;saved=ok(client.put(path+'/quotation',json=q))
    assert ok(client.get(path))['elements']==before['elements'] and ok(client.get(path))['rooms']==before['rooms']
    for action,payload in [('import',{}),('room-layout',{'layout':'combined'}),('room-layout',{'layout':'rooms'})]:
        saved=ok(client.post(path+'/quotation/'+action,json={'revision':saved['revision'],**payload}))
    assert len(saved['lines'])==1 and saved['lines'][0]['room']=='Общая зона'
    backup=client.get(path+'/backup');copy=ok(client.post('/api/projects/import',files={'file':('groups.zip',backup.content,'application/zip')}))
    restored=ok(client.get(f'/api/projects/{copy["id"]}/quotation'))
    assert restored['room_aliases']==saved['room_aliases'] and restored['lines'][0]['room']=='Общая зона'


def test_group_names_reject_cycles(client):
    q=ok(client.post('/api/quotations',json={}))
    response=client.put(f'/api/quotations/{q["id"]}',json={**q['quotation'],'room_aliases':{'A':'B','B':'A'}})
    assert response.status_code==422


def test_selective_copy_preserves_existing_rooms_until_replacement_is_requested(client):
    pid,body,source,target,room,items=prepared(client);path=f'/api/projects/{pid}'
    existing=ok(client.post(path+'/rooms',json={'name':room['name'],'page_id':target['id'],
        'polygon':[{'x':.6,'y':.6},{'x':.9,'y':.6},{'x':.9,'y':.9},{'x':.6,'y':.9}]}))
    request={'source_page_id':source['id'],'target_page_ids':[target['id']],'room_ids':[room['id']],
        'copy_calibration':False,'copy_display':False}
    result=ok(client.post(path+'/rooms/transfer',json=request));assert not result['changed']
    result=ok(client.post(path+'/rooms/transfer',json={**request,'replace_matching':True}))
    copied=next(r for r in ok(client.get(path))['rooms'] if r['id']==existing['id'])
    assert copied['polygon']==room['polygon'] and copied['wet'] and result['copied_rooms']==1
    assert len(ok(client.get(path))['rooms'])==3


def test_room_merge_preserves_all_physical_frames_and_their_commercial_terms(client):
    from test_frame_goods import scene,frames
    pid,groups,points,_=scene(client);path=f'/api/projects/{pid}';qpath=path+'/quotation'
    q=ok(client.get(qpath));q=ok(client.post(qpath+'/room-layout',json={'revision':q['revision'],'layout':'rooms'}))
    for line in frames(q):line.update(unit_price='77',discount='10')
    q=ok(client.put(qpath,json=q));before=ok(client.get(path));money=q['partner']['totals']
    q['room_aliases']={'Ванная':'Общая зона','Кухня':'Общая зона'}
    for line in q['lines']:line.update(room='Общая зона',room_group_only=True,overrides=[*line['overrides'],'room'])
    q['apply_to_plan']=True;q=ok(client.put(qpath,json=q))
    assert sum(Decimal(line['quantity']) for line in frames(q))==4
    assert q['partner']['totals']==money and ok(client.get(path))['elements']==before['elements']
    q=ok(client.post(qpath+'/room-layout',json={'revision':q['revision'],'layout':'combined'}))
    q=ok(client.post(qpath+'/room-layout',json={'revision':q['revision'],'layout':'rooms'}))
    assert sum(Decimal(line['quantity']) for line in frames(q))==4
    assert {line['room'] for line in q['lines']}=={'Общая зона'} and q['partner']['totals']==money


def test_price_free_word_export_keeps_authored_room_groups(client):
    import io
    from docx import Document
    pid,body,source,target,room,items=prepared(client);path=f'/api/projects/{pid}'
    q=ok(client.get(path+'/quotation'));q['room_layout']='rooms'
    assert len(q['lines'])==1 and len(q['lines'][0]['source_ids'])==2
    for line in q['lines']:line.update(room='Группа для клиента',room_group_only=True)
    response=client.post(path+'/quotation/sku.docx',json=q)
    assert response.is_success,response.text
    doc=Document(io.BytesIO(response.content))
    assert len(doc.tables[0].rows)==2,'The single authored CP row must not split into extra SKU rows'
    assert doc.tables[0].rows[1].cells[3].text=='3,75'
