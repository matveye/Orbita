import json,base64,pathlib,wave,math
p=pathlib.Path(__file__).resolve().parent/'src'
def enc(f):return base64.b64encode((p/f).read_bytes()).decode()
source=(p/'show.html').read_text(encoding='utf-8-sig')
source=source.replace('@@ROCKS',enc('rockatlas.png'))
data=json.loads((p/'data.json').read_text(encoding='utf-8-sig'))
sounds=[]
for j in range(32):
 a=[]
 for k in ([2,3] if j<31 else [2]):
  f=f'p{j}-{k}.wav'
  with wave.open(str(p/f)) as w:assert w.getnframes()>44100
  a.append(enc(f))
 sounds.append(a)
for name,thing in [('DATA',data),('MAPS',[enc(('surfaces/' if i>=12 else '')+f'{i}.webp') if i not in (8,10) else None for i in range(31)]),('VOICE',sounds)]:
 source=source.replace('@@'+name,json.dumps(thing,ensure_ascii=False))
source=source.replace('@@FOXY',json.dumps({k:enc(k+'.webp') for k in ['WAVE','TALK','THUMBS_UP','CHEER','mouth']})).replace('@@MARKS',(p/'timings.json').read_text()).replace('@@CENTERS',(p/'mouth.json').read_text()).replace('@@ICON',enc('head.png'))
source=source.replace('@@TRACKS',json.dumps([enc(f'clip{j}.mp3') if j!=10 else None for j in range(12)])).replace('@@LEVELS',json.dumps([a if j!=10 else None for j,a in enumerate(json.loads((p/'levels.json').read_text()))]))
(p.parent/'Orbita.html').write_text(source,encoding='utf-8')
