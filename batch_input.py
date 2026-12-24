"""Локальный выбор файлов и передача через канал компонентов Streamlit."""
import base64
from io import BytesIO
from uuid import uuid4

import streamlit as st
from intake import read_history
from local_concepts import concept_paths, project_folders, project_docs

MB = 1024**2


def accept(state, msg):
    kind = msg["kind"]
    if kind == "reset":
        state.clear()
        state.update(token=msg["token"], raw=BytesIO(), docs=[], errors=[])
        return
    if msg["token"] != state.get("token") or state.get("done"):
        raise ValueError
    if kind == "book":
        raw = state["raw"]
        if raw.tell() != msg["offset"]:
            raise ValueError
        data = base64.b64decode(msg["body"], validate=True)
        if raw.tell()+len(data)>60*MB or len(data)>3*MB:
            raise ValueError
        raw.write(data)
        if msg["last"]:
            raw.name = msg["name"]
            if not raw.name.lower().endswith((".xls",".xlsx",".csv")):
                raise ValueError
            state["sheet"], state["keys"] = read_history(raw, with_targets=True)
            state.pop("raw")
        return
    if kind != "docs" or "keys" not in state or msg["offset"] != len(state["docs"]):
        raise ValueError
    for item in msg["items"]:
        name, body = item[:2]
        reason = item[2] if len(item)>2 else ""
        if not isinstance(name,str) or not name.lower().endswith(".docx"):
            raise ValueError
        content = base64.b64decode(body, validate=True)
        if len(content)>15*MB:
            raise ValueError
        if not content:
            state["errors"].append(name)
        doc = BytesIO(content)
        doc.name = name
        doc.read_error = "" if content else {
            "empty":"Файл пуст",
            "large":"Размер файла превышает 15 МБ",
            "NotAllowedError":"Браузер не получил доступ к файлу",
            "NotFoundError":"Файл перемещен или удален",
            "NotReadableError":"Браузер не смог прочитать файл с диска",
            "SecurityError":"Браузер запретил чтение файла",
        }.get(reason,"Не удалось получить содержимое файла из браузера")
        doc.file_id = (state["token"],len(state["docs"]))
        state["docs"].append(doc)
    state["done"] = msg["last"]


def receive():
    msg = st.session_state["petrovich_pick"]["transfer"]
    state = st.session_state.batch_upload
    st.session_state.pop("batch_data", None)
    try:
        accept(state, msg)
        project = st.session_state.batch_input_mode == "Из проекта"
        if project and msg["kind"] == "book" and msg["last"]:
            try:
                state["docs"] = project_docs(state["keys"])
                state["errors"] = [f.name for f in state["docs"] if f.read_error]
                state["done"] = True
            except OSError:
                state["error"] = "Нет доступа к папке. Проверьте права Терминала на чтение и повторите запуск."
    except Exception:
        state.clear()
        state["error"] = ("Не удалось прочитать список. Проверьте формат файла, колонку Key, даты и уникальность номеров."
                          if msg.get("kind") == "book" else "Ошибка передачи. Выберите файлы повторно.")
    state["ack"] = msg.get("seq")


picker = st.components.v2.component("petrovich_batch_input", css="""
.wrap {font:15px/1.45 'Courier New',monospace;color:#242936}
.grid {display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
.box {display:flex;align-items:center;gap:12px;padding:14px;min-height:110px;box-sizing:border-box;
background:#f6f7f8;border:1px solid #d6d9df;border-radius:9px;margin-top:8px}
button {border-radius:8px;background:white;border:1px solid #caced4;font:inherit;color:inherit;
cursor:pointer;flex:none;padding:10px 14px}
button:hover {border-color:#005ab6;color:#005ab6}
.clear {border:0;background:transparent;padding:4px}
small, #progress {font:inherit;font-size:14px;overflow-wrap:anywhere}
#progress,details {margin-top:12px}
summary {cursor:pointer}
pre {white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;max-height:180px;overflow:auto}
@media(max-width:720px){.grid{grid-template-columns:1fr}.box{flex-wrap:wrap}}
""",html="""
<div class="wrap"><div class="grid">
<div>1. Концепции (необязательно)<div class="box"><input id="directory" type="file" webkitdirectory directory multiple hidden>
<input id="docs" type="file" accept=".docx" multiple hidden>
<button id="pick"></button><small id="source"></small><button class="clear" id="clearDocs" aria-label="Очистить концепции" hidden>×</button></div></div>
<div>2. Список инициатив (Excel или CSV)<div class="box"><input id="sheet" type="file" accept=".xlsx,.xls,.csv" hidden>
<button id="choose">Выбрать файл</button><small id="book">XLS, XLSX или CSV, до 60 МБ</small><button class="clear" id="clearBook" aria-label="Очистить список" hidden>×</button></div></div>
</div><div role="status" id="progress"></div>
<details hidden><summary></summary><pre></pre></details></div>
""", js=r"""
export default function({parentElement: root, data, setTriggerValue}) {
  const q = s => root.querySelector(s);
  const el = q('.wrap');
  const folder = data.folder;
  if (!el.local || el.local.folder !== folder || el.local.session !== data.session) {
    const s = el.local = {folder,session:data.session,docs:[],book:null,rev:0};
    const docs=q(folder?'#directory':'#docs'), sheet=q('#sheet');
    docs.toggleAttribute('webkitdirectory',folder);
    docs.toggleAttribute('directory',folder);
    q('#pick').textContent=folder?'Выбрать папку':'Выбрать файлы';
    q('#source').textContent='DOCX, до 15 МБ на файл';
    q('#book').textContent='XLS, XLSX или CSV, до 60 МБ';
    q('#clearDocs').hidden=q('#clearBook').hidden=true;
    q('details').hidden=true;
    q('#progress').textContent='';
    q('#pick').hidden=!!data.local;
    if(data.local){
      q('#source').textContent=data.local+' · DOCX — '+data.paths.length;
      q('details').hidden=false;
      q('summary').textContent='Список документов ('+data.paths.length+')';
      q('pre').textContent=data.paths.join('\n');
      q('#progress').textContent='Загрузите список инициатив. Приложение найдет концепции по номерам из столбца Key.';
    }
    // Read names locally. Open the content only for keys in the register.
    const walk = async (dir, prefix, out) => {
      for await (const entry of dir.values()) {
        const name=entry.name, path=prefix+'/'+name;
        if(entry.kind==='directory')await walk(entry,path,out);
        else if(valid(name))out.push({name,webkitRelativePath:path,handle:entry});
      }
    };
    q('#pick').onclick=async()=>{
      if(!folder || typeof window.showDirectoryPicker!=='function' || s.legacy){
        docs.click();return;
      }
      try {
        const dir=await window.showDirectoryPicker({mode:'read'});
        if(el.local!==s)return;
        const list=[];
        q('#progress').textContent='Поиск DOCX в папке…';
        q('#pick').disabled=true;
        await walk(dir,dir.name,list);
        if(el.local===s)selectDocs(list,dir.name);
      } catch(err) {
        if(err.name==='AbortError')return;
        s.legacy=true;
        q('#progress').textContent='Не удалось открыть папку. Нажмите «Выбрать папку» еще раз для стандартного выбора через браузер.';
      } finally {q('#pick').disabled=false;}
    };
    q('#choose').onclick=()=>sheet.click();
    const MB=1024**2;
    const path=f=>f.webkitRelativePath || f.name;
    const label=f=>{
      const id=f.name.match(/INITIATIVE-\d+/i);
      return id?id[0].toUpperCase()+'.docx':f.name;
    };
    const encode=blob=>new Promise((resolve,reject)=>{
      const r=new FileReader();
      r.onload=()=>resolve(r.result.split(',')[1]);
      r.onerror=()=>reject(r.error || Error("Не удалось прочитать файл."));
      r.readAsDataURL(blob);
    });
    async function run() {
      const rev=++s.rev, token=Date.now().toString(36)+Math.random().toString(36).slice(2);
      const current=()=>el.local===s && rev===s.rev && el.isConnected;
      const status=text=>{if(current())q('#progress').textContent=text};
      const book=s.book, files=s.docs;
      let n=0;
      const send=async msg=>{
        if(!current())throw Error();
        const seq=token+'-'+(++n);
        return new Promise((resolve,reject)=>{
          const timer=setTimeout(()=>reject(Error("Нет ответа от приложения. Проверьте соединение и выберите файл повторно.")),90000);
          s.pending={seq,finish:reply=>{
            clearTimeout(timer);
            if(reply.error || !current())reject(Error(reply.error||''));
            else resolve(reply);
          }};
          s.send('transfer',{...msg,seq,token});
        });
      };
      try {
        status(book?'Чтение списка инициатив…':(files.length?'Загрузите список инициатив':(q('#clearDocs').hidden?'':'В папке нет документов DOCX')));
        await send({kind:'reset'});
        if(!book)return;
        if(!book.size || book.size>60*MB)throw Error('Выберите непустой список размером до 60 МБ.');
        let reply;
        for(let i=0;i<book.size;i+=2*MB){
          reply=await send({kind:'book',name:book.name,offset:i,
            body:await encode(book.slice(i,i+2*MB)),last:i+2*MB>=book.size});
        }
        const keys=new Set(reply.keys);
        if(data.local){
          status('Инициатив в списке — '+keys.size+'. Отобрано документов — '+reply.count+'.');
          return;
        }

        const selected=files.filter(f=>{
          const stem=f.name.slice(0,-5).toUpperCase();
          if(/^\d+$/.test(stem))return keys.has('INITIATIVE-'+stem);
          const ids=Array.from(stem.matchAll(/(?:^|[^A-Z0-9])(INITIATIVE-\d+)(?![A-Z0-9])/g),m=>m[1]);
          return ids.some(k=>keys.has(k)) || (!folder && !ids.length);
        });
        if(!selected.length){
          await send({kind:'docs',offset:0,items:[],last:true});
          status(files.length?'Совпадений по именам нет. Проверьте номера или продолжите без DOCX.':'Можно рассчитать без DOCX или добавить документы.');
          return;
        }
        for(let i=0;i<selected.length;){
          const offset=i,items=[];
          let size=0;
          status('Передано документов — '+i+' из '+selected.length);
          while(i<selected.length && items.length<50 && (!items.length || selected[i].handle || size+selected[i].size<=3*MB)){
            const entry=selected[i++];
            let f=entry;
            if(entry.handle){
              try {f=await entry.handle.getFile();}
              catch(err){items.push([path(entry),'',err.name||'NotReadableError']);continue;}
              if(items.length && size+f.size>3*MB){i--;break;}
            }
            let body='',reason='';
            if(f.size>15*MB)reason='large';
            else {
              try {
                const bytes=await f.arrayBuffer();
                if(!bytes.byteLength)reason='empty';
                else if(bytes.byteLength>15*MB)reason='large';
                else body=await encode(new Blob([bytes]));
              } catch(err) {
                try {body=await encode(f.slice(0,f.size));}
                catch(retry){reason=retry.name||err.name;}
              }
            }
            items.push([path(entry),body,reason]);
            size+=f.size;
          }
          await send({kind:'docs',offset,items,last:i===selected.length});
        }
        status('Инициатив в списке — '+keys.size+'. Отобрано документов — '+selected.length+'.');
      } catch(err){status(err.message);}
    }
    const valid=name=>/\.docx$/i.test(name)&&!/^(~\$|\._)/.test(name);
    docs.onclick=()=>{docs.value='';};
    docs.onchange=()=>{
      if(!docs.files.length)return;
      selectDocs(Array.from(docs.files).filter(f=>valid(f.name)),path(docs.files[0]).split('/')[0]);
    };
    function selectDocs(list,rootName){
      q('#clearDocs').hidden=false;
      s.docs=list;
      const title=folder?(/[≠†®™•]/.test(rootName)?'Папка выбрана':rootName):'Выбранные файлы';
      q('#source').textContent=title+' · DOCX — '+s.docs.length;
      q('details').hidden=!s.docs.length;
      q('summary').textContent='Список документов ('+s.docs.length+')';
      q('pre').textContent=s.docs.map(label).sort().join('\n');
      run();
    };
    q('#clearDocs').onclick=()=>{
      s.docs=[];q('details').hidden=q('#clearDocs').hidden=true;
      q('#source').textContent='DOCX, до 15 МБ на файл';run();
    };
    q('#clearBook').onclick=()=>{
      s.book=null;q('#clearBook').hidden=true;
      q('#book').textContent='XLS, XLSX или CSV, до 60 МБ';run();
    };
    sheet.onchange=()=>{
      if(!sheet.files.length)return;
      q('#clearBook').hidden=false;
      s.book=sheet.files[0];
      q('#book').textContent=s.book.name;
      sheet.value='';run();
    };
  }
  const state=el.local;
  state.send=setTriggerValue;
  if(state.pending && data.ack===state.pending.seq){
    const pending=state.pending;
    state.pending=null;
    pending.finish(data);
  }
}
""")


def upload(source):
    if ("petrovich_pick" not in st.session_state or
            st.session_state.get("batch_input_mode") != source):
        st.session_state.batch_upload = {}
        st.session_state.batch_input_mode = source
        st.session_state.batch_session = uuid4().hex
    state = st.session_state.batch_upload
    folder = source == "Папка"
    project = source == "Из проекта"
    paths = []
    if project:
        try:
            roots = project_folders()
            paths = sorted(str(f.relative_to(d)) for d in roots for f in concept_paths(d))
        except OSError:
            st.error("Папка недоступна. Проверьте доступ Терминала к выбранной папке и повторите запуск.")
            return {}
    picker(key="petrovich_pick",on_transfer_change=receive,
           data=dict(folder=folder,local="Концепции проекта" if project else "",paths=paths,
                     count=len(state.get("docs",[])),session=st.session_state.batch_session,
                     keys=state.get("keys",[]),ack=state.get("ack"),error=state.get("error")))
    return state
