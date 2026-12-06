"""Build a local A/B contact sheet and auditable input gallery from platform records."""
import argparse
import html
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


def read(path):
    return json.loads(path.read_text())


def report(root):
    record=read(root/'run-record.json')
    notes=read(root/'validation-notes.json') if (root/'validation-notes.json').is_file() else {}
    sections=[];outputs=[]
    for case in record.get('cases',[]):
        source=Path(case['task']);folder=root/('legacy' if case['mode']=='legacy-v2' else 'upgraded')
        if not folder.is_dir():shutil.copytree(source.parent,folder)
        task=read(folder/'task.json') if (folder/'task.json').is_file() else read(source)
        cards=[]
        for i,item in enumerate(task['plan']['images'],1):
            relative=folder.name+'/'+item['path']
            cards.append('<figure><img src="'+html.escape(relative)+'"><figcaption>'+html.escape(f"{i}. {item.get('role','reference')}: {item['purpose']}")+'<br>'+html.escape(item.get('source',''))+'<br>'+html.escape(item.get('reason',''))+'<br><small>SHA-256 '+html.escape(item['sha256'])+'</small></figcaption></figure>')
        for i,item in enumerate(task['plan']['images'],1):
            for panel in item.get('panels',[]):
                relative=folder.name+'/'+panel['path']
                cards.append('<figure><img src="'+html.escape(relative)+'"><figcaption>'+html.escape(f"{i}.{panel['panel']}: {panel['purpose']}")+'<br>'+html.escape(panel.get('source',''))+'<br>'+html.escape(panel.get('reason',''))+'</figcaption></figure>')
        sections.append('<h2>'+html.escape(case['mode'])+'</h2><p>Status: '+html.escape(task['status'])+'</p><div class="inputs">'+''.join(cards)+'</div>')
        if task.get('results'):
            output=folder/Path(task['results'][-1]['path']).name
            if output.is_file():outputs.append((case['mode'],output))
    if len(outputs)==2:
        width,height=960,600;sheet=Image.new('RGB',(width*2,height+45),'#202329');draw=ImageDraw.Draw(sheet)
        for i,(label,path) in enumerate(sorted(outputs,key=lambda r:r[0]!='legacy-v2')):
            with Image.open(path) as im:
                fitted=ImageOps.contain(im.convert('RGB'),(width,height))
                sheet.paste(fitted,(i*width+(width-fitted.width)//2,45+(height-fitted.height)//2))
            draw.text((i*width+20,16),label.upper(),fill='white')
        sheet.save(root/'comparison.jpg',quality=94)
    intro='<h1>Reference and control-image acceptance</h1><p>Project copy: '+html.escape(record.get('project_id',''))+'</p><p>Original project: '+html.escape(record['source_project'])+'</p>'
    intro+='<p>'+html.escape(record.get('error',''))+'</p>'
    intro+=''.join('<p>'+html.escape(note)+'</p>' for note in notes.get('notes',[]))
    if len(outputs)==2:intro+='<img class="comparison" src="comparison.jpg">'
    controls='<h2>Target controls</h2><div class="inputs">'+''.join('<figure><img src="upgraded/'+name+'.png"><figcaption>'+label+'</figcaption></figure>' for name,label in [('render','White-model target camera'),('source-colour','Source-colour projection; transparent pixels have no observation'),('colour-ids','Object identities at the target camera'),('depth','Near white, far black'),('skeleton','Visible rig skeleton')] if (root/'upgraded'/(name+'.png')).is_file())+'</div>'
    text='<!doctype html><meta charset="utf-8"><title>Image references acceptance</title><style>body{font:16px system-ui;background:#171a20;color:#eee;max-width:1500px;margin:30px auto;padding:20px}.inputs{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:16px}figure{margin:0;padding:12px;background:#262b35;overflow-wrap:anywhere}img{max-width:100%;max-height:300px;object-fit:contain;background:#111}.comparison{max-height:none;width:100%}small{font-size:11px;color:#bbc}figcaption{margin-top:10px}</style>'+intro+controls+''.join(sections)
    (root/'report.html').write_text(text)
    inventory=[dict(mode=c['mode'],images=read(Path(c['task']))['plan']['images']) for c in record.get('cases',[])]
    (root/'input-inventory.json').write_text(json.dumps(inventory,ensure_ascii=False,indent=2))
    print(root/'report.html')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('root',type=Path);args=parser.parse_args();report(args.root)
