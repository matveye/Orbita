"""Local voice builder. Runs with the standard library only."""
import array, base64, getpass, hashlib, io, json, math, os, sys, wave
import urllib.request, urllib.error
from pathlib import Path

HERE=Path(__file__).resolve().parent
MODEL="gemini-3.8-flash-tts"
STYLE=("Глеб — молодой лис, дружелюбный экскурсовод школьного планетария. "
       "Говори на естественном русском языке с лёгкой улыбкой и живым любопытством. "
       "Представь, что делишься открытием с ребятами восьми лет. Спокойный разговорный темп. "
       "Делай небольшие паузы между мыслями. Вопросы задавай с искренним интересом. "
       "Избегай дикторской манеры и преувеличенных эмоций.")
URL="https://generativelanguage.googleapis.com/v1beta/interactions"
def request_for(text):
    return {"model":MODEL, "input":[{"type":"user_input","content":[
        {"type":"text","text":text,"annotations":[{"type":"speech_metadata","style":STYLE}]}]}],
        "response_format":{"type":"audio"},"generation_config":{"speech_config":[{"voice":"Puck"}]}}
class Direct(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None
import time, re
LIMITS="https://aistudio.google.com/rate-limit?timeRange=last-28-days"

def quota_wait(error, attempt):
    try:
        detail=json.loads(error.read(65536)).get("error",{})
    except (ValueError,AttributeError,OSError):
        detail={}
    info=json.dumps(detail).lower()
    if re.search(r'per[ _-]?day|daily|\brpd\b|per[ _-]?24[ _-]?hours',info):
        raise ValueError("Google сообщил о суточном лимите. После сброса запусти снова. Лимиты проекта "+LIMITS)
    if re.search(r'limit:\s*0\b',info):
        raise ValueError("Google указал нулевую квоту. Проверь доступ к модели в проекте "+LIMITS)
    if attempt>=3:
        raise ValueError("Google снова вернул 429 после трёх повторов. Проверь лимиты проекта "+LIMITS)
    waits=[65*(2**attempt)]
    header=(error.headers or {}).get('Retry-After','')
    if header.isdigit():waits.append(int(header)+1)
    for value in re.findall(r'(?:retrydelay"\s*:\s*"|retry in )(\d+(?:\.\d+)?)s',info):
        waits.append(math.ceil(float(value))+1)
    delay=max(waits)
    if delay>600:
        raise ValueError(f"Google просит подождать около {math.ceil(delay/60)} мин. Затем запусти снова. "+LIMITS)
    print(f"Лимит Google (429). Жду {delay} с и повторю эту реплику автоматически ({attempt+1}/3).",flush=True)
    time.sleep(delay)

class Requests:
    def __init__(self):
        self.last=None
        day=time.strftime("%Y%m%d",time.gmtime(time.time()-8*3600))
        self.usage=HERE/'Puck-audio'/('quota-'+day+'.txt')
        self.usage.parent.mkdir(exist_ok=True)
        self.remaining=(4 if day=="20261223" else 10)-(int(self.usage.read_text()) if self.usage.exists() else 0)
        self.cap=4 if day=="20261223" else 10
    def fetch(self,key,body):
        if self.remaining<=0:
            raise ValueError("Пауза по плану бесплатного тарифа. После 13:00 следующего дня (UTC+5) запусти снова.")
        for attempt in range(4):
            if self.last is not None:
                pause=self.last+21-time.monotonic()
                if pause>0:time.sleep(pause)
            self.last=time.monotonic()
            try:
                result=fetch(key,body)
                self.remaining-=1
                temp=self.usage.with_suffix('.tmp')
                temp.write_text(str(self.cap-self.remaining))
                temp.replace(self.usage)
                return result
            except urllib.error.HTTPError as error:
                if error.code!=429:raise
                try:quota_wait(error,attempt)
                finally:error.close()


def fetch(key,body):
    req=urllib.request.Request(URL,data=body,headers={"x-goog-api-key":key,"Content-Type":"application/json"})
    try:
        with urllib.request.build_opener(Direct()).open(req,timeout=140) as response:
            data=json.load(response)
    except urllib.error.HTTPError as error:
        if error.code==429:raise
        reason={400:"Проверь ключ и доступность модели.",401:"Проверь ключ.",
                403:"У проекта нет доступа к модели.",404:"Модель недоступна.",
                429:"Лимит запросов. Продолжи позже."}.get(error.code,"Повтори запуск позже.")
        raise ValueError(f"Google вернул код {error.code}. {reason}") from None
    clips=[c for s in data.get("steps",[]) if s.get("type")=="model_output"
           for c in s.get("content",[]) if c.get("type")=="audio" and c.get("data")]
    if not clips:
        raise ValueError("Google не вернул аудиозапись.")
    return base64.b64decode(clips[-1]["data"],validate=True)

def prepare(blob):
    with wave.open(io.BytesIO(blob)) as wav:
        rate=wav.getframerate()
        if wav.getnchannels()!=1 or wav.getsampwidth()!=2 or not .5<wav.getnframes()/rate<90:
            raise ValueError("Проверь формат аудио от Google.")
        raw=wav.readframes(wav.getnframes())
        if len(raw)!=wav.getnframes()*2:raise ValueError("Запись не загрузилась целиком.")
    samples=array.array('h',raw)
    peak=max(map(abs,samples))
    if peak<80:raise ValueError("Пустая запись.")
    gain=min(29000/peak,5)
    signal=array.array('h',(round(s*gain) for s in samples))
    out=io.BytesIO()
    with wave.open(out,'wb') as wav:
        wav.setparams((1,2,rate,0,'NONE',''))
        wav.writeframes(signal.tobytes())
    marks=[]
    size=rate//25
    for i in range(0,len(signal),size):
        frame=signal[i:i+size]
        r=math.sqrt(sum(s*s for s in frame)/len(frame))/29000
        marks.append('0' if r<.022 else '2' if r<.11 else '3' if r<.16 else '1')
    return base64.b64encode(out.getvalue()).decode('ascii'),''.join(marks)

decoder=json.JSONDecoder()
def read_at(html,marker):
    i=html.index(marker)+len(marker)
    return decoder.raw_decode(html,i)[0]
def replace_at(html,marker,value):
    i=html.index(marker)+len(marker)
    end=decoder.raw_decode(html,i)[1]
    return html[:i]+json.dumps(value,separators=(',',':'))+html[end:]
def confirm(question):
    print(question)
    while True:
        reply=getpass.getpass("Только цифра 1 и Enter для запуска или 0 и Enter для выхода. Ввод скрыт. ").strip()
        if reply=='1':return True
        if reply in ('0',''):
            print("Остановлено. Готовые записи сохранены.")
            return False
        print("Здесь нужен ответ 1 или 0. Для ключа будет отдельный запрос.")

def split_pair(blob,left,right):
    with wave.open(io.BytesIO(blob)) as wav:
        rate=wav.getframerate()
        if wav.getnchannels()!=1 or wav.getsampwidth()!=2:return
        x=array.array('h',wav.readframes(wav.getnframes()))
    step=rate//100
    levels=[max(map(abs,x[i:i+step])) for i in range(0,len(x),step)]
    if not levels or max(levels)<80:return
    threshold=max(55,max(levels)*.013)
    active=[i for i,v in enumerate(levels) if v>threshold]
    if not active:return
    start,end=active[0],active[-1]
    expected=len(left)/(len(left)+len(right))
    gaps=[]
    for a,b in zip(active,active[1:]):
        if b-a<60 or min(a-start,end-b)<135:continue
        fraction=(a-start)/(a-start+end-b)
        if abs(fraction-expected)<.115:
            gaps.append((b-a,a,b))
    gaps.sort(reverse=True)
    if not gaps or (len(gaps)>1 and gaps[1][0]>.75*gaps[0][0]):return
    _,a,b=gaps[0]
    def pack(samples):
        buf=io.BytesIO()
        with wave.open(buf,'wb') as out:
            out.setparams((1,2,rate,0,'NONE',''))
            out.writeframes(samples.tobytes())
        return buf.getvalue()
    return pack(x[:(a+21)*step]),pack(x[(b-18)*step:])

def generate(requests,key,jobs,lines,i):
    j,k,name,body,path=jobs[i]
    path.parent.mkdir(exist_ok=True)
    if i and not k and i+1<len(jobs) and jobs[i+1][:2]==(j,1) and not jobs[i+1][-1].exists():
        other=jobs[i+1][-1]
        left,right=lines[i][3],lines[i+1][3]
        folder=path.parent/'originals'
        folder.mkdir(exist_ok=True)
        original=folder/(path.stem+'-'+other.stem+'.wav')
        if not original.exists():
            print("Записываю рассказ и факт вместе.",flush=True)
            data=request_for(left+' <long pause> '+right)
            data['input'][0]['content'][0]['annotations'][0]['style']+=" Между двумя отдельными репликами выдержи две секунды тишины."
            blob=requests.fetch(key,json.dumps(data,ensure_ascii=False).encode())
            with original.open('xb') as f:f.write(blob)
        pair=split_pair(original.read_bytes(),left,right)
        if pair:
            prepare(pair[0]);prepare(pair[1])
            with other.open('xb') as f:f.write(pair[1])
            return pair[0]
        print("Нет однозначной паузы. Запишу эти реплики отдельно.")
    return requests.fetch(key,body)


def build(saved_key=None):
    import msvcrt
    with (HERE/'Puck-audio.lock').open('a+b') as handle:
        handle.seek(0)
        try:msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError("Запись уже идёт в другом окне.")
        return record(saved_key)
def record(saved_key):
    source=(HERE/'Orbita.html').read_text(encoding='utf-8-sig')
    script=(HERE/'Puck.html').read_text(encoding='utf-8-sig')
    lines=read_at(script,'const lines=')
    voices=read_at(source,',sounds=')
    marks=read_at(source,', events=')
    data=read_at(source,'const data=')
    if len(lines)!=63 or len(set((j,k) for j,k,_,_ in lines))!=63 or any(
        j<31 and text!=data[j][k+2] for j,k,_,text in lines):
        raise ValueError("Файлы Orbita.html и Puck.html из разных версий.")
    jobs=[]
    for i,(j,k,name,text) in enumerate(lines):
        body=json.dumps(request_for(text),ensure_ascii=False).encode()
        digest=hashlib.sha256(body).hexdigest()[:14]
        path=HERE/'Puck-audio'/f'{i:02}-{digest}.wav'
        jobs.append((j,k,name,body,path))
    print("Глеб  •  Gemini 3.8 Flash TTS  •  Puck")
    print("В Google отправляются тексты реплик и указания по интонации. Возможна плата по тарифу Google.")
    if not saved_key:print("Ключ используется только для запросов Google и не сохраняется в файлах.")
    requests=Requests()
    key=saved_key or ''
    print("Между началами запросов минимум 21 секунд. При временном лимите программа подождёт сама.")
    for i,(j,k,name,body,path) in enumerate(jobs):
        if i==1:
            count=sum(not job[-1].exists() for job in jobs[1:])
            if count and not saved_key and not confirm(f"Озвучить ещё {count} реплик и собрать копию?"):
                return
        print(f'{i+1}/63  {name}',flush=True)
        if path.exists():
            blob=path.read_bytes()
            result=prepare(blob)
        else:
            if i==0 and not saved_key and not confirm("Создать пробную запись приветствия?"):return
            if not key:
                key=os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY')
                if not key:
                    print("Получить ключ можно на https://aistudio.google.com/apikey")
                    key=getpass.getpass('Вставь ключ Google и нажми Enter. Символы скрыты. ').strip()
                if not key:return
            blob=generate(requests,key,jobs,lines,i)
            result=prepare(blob)
            path.parent.mkdir(exist_ok=True)
            with path.open('xb') as f:f.write(blob)
        voices[j][k],marks[j][k]=result
        if i==0 and not saved_key:
            print("Приветствие сохранено в",path)
            import winsound
            winsound.PlaySound(str(path),winsound.SND_FILENAME|winsound.SND_NODEFAULT)
    html=replace_at(replace_at(source,', events=',marks),',sounds=',voices)
    out=HERE/'Orbita-Puck.html'
    n=2
    while out.exists():
        out=HERE/f'Orbita-Puck-{n}.html'
        n+=1
    temp=out.with_suffix('.tmp')
    temp.write_text(html,encoding='utf8',newline='\n')
    temp.rename(out)
    print("Готово. Для показа нужен только файл",out)
if __name__=='__main__':
    try:build()
    except (EOFError,KeyboardInterrupt):print("Остановлено.")
    except (urllib.error.URLError,TimeoutError):print("Не удалось связаться с Google. Проверь подключение.")
    except (ValueError,wave.Error) as e:print(e)
    except Exception as e:print('Не удалось завершить сборку.',type(e).__name__)
    finally:print("При повторном запуске готовые записи используются снова.")
