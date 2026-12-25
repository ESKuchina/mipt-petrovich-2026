import math
import effort
import pandas as pd
import hashlib
import re
from intake import combine_histories, concept, covers, workload, matched, read_history, DEFAULT_LOAD
from catalog import load_catalog, options, existing, document, lookup, MULTI, SPLITS
from datetime import date, timedelta, datetime, time
from zipfile import BadZipFile
import streamlit as st

from pipeline import ROOT, artifacts, web_prediction

st.set_page_config(page_title="Срок инициативы", page_icon="📅", layout="wide")
st.html("""
<style>
.stApp, .stApp :is(h1,h2,h3,p,label,input,button,small,textarea,li,summary),
[data-testid="stMetricValue"], [data-testid="stFileUploaderDropzone"] small,
[data-baseweb="calendar"], [data-baseweb="popover"] {
  font-family: "Courier New", Courier, monospace !important;
}
.stMainBlockContainer {max-width: 1440px; padding-top: 4rem;}
.stApp h1 {font-size:clamp(1.65rem,3vw,2.4rem); line-height:1.16;}
.stApp h3 {font-size:1.3rem;}
.stApp :is(h1,h3) {color:#212936; font-weight:700;}
.case-label {color:#212936; font:400 1rem/1.5 "Courier New", Courier, monospace;}
[data-testid="stMetricValue"] {color:#0056B8;font-weight:700;}
.st-key-result {background:#F6F7F9; border-color:#DADDE2 !important;}
.stApp input {font-size:1rem;}
.st-key-result button[kind="primary"] {min-height:48px;width:100%;background:#0056B8;color:white;}
.st-key-result button[kind="primary"] p {font-size:1.22rem;font-weight:700;}
.st-key-result button[kind="primary"]:hover {box-shadow:0 3px 8px #0002;}
[data-testid="stStatusWidgetRunningIcon"] > * {display:none !important;}
[data-testid="stStatusWidgetRunningIcon"] {
  display:grid !important; place-items:center; animation:none !important;
}
[data-testid="stStatusWidgetRunningIcon"]::before {
  content:""; display:block; width:16px; height:16px;
  border:2px solid #DADDE2; border-top-color:#0056B8; border-radius:50%;
  animation:estimate-spin .9s linear infinite;
}
@keyframes estimate-spin {to {transform:rotate(360deg)}}
@media (prefers-reduced-motion: reduce) {
  [data-testid="stStatusWidgetRunningIcon"]::before {animation:none}
}
[data-testid="stToolbar"], [data-testid="stToolbar"] *,
[data-testid="stMainMenu"], .stAppDeployButton {visibility:hidden !important;}
[data-testid="stToolbar"] [data-testid="stStatusWidgetRunningIcon"],
[data-testid="stStatusWidgetRunningIcon"]::before {visibility:visible !important;}
[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"]) button > *,
[data-testid="stFileUploaderDropzoneInstructions"] > * {display:none !important;}
[data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"]) button::after {
  content:"Выбрать файл"; font:400 1rem "Courier New",monospace;
}
[data-testid="stFileUploaderDropzoneInstructions"]::after {
  content:"Формат DOCX, до 15 МБ"; font:400 .9rem "Courier New",monospace;
}
:is(.st-key-history-file,.st-key-extra-file,.st-key-batch-sheet) [data-testid="stFileUploaderDropzoneInstructions"]::after {content:"XLS, XLSX или CSV, до 60 МБ";}
.st-key-batch-dir [data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"]) button::after {content:"Выбрать папку";}
.st-key-batch-files [data-testid="stFileUploaderDropzone"]:has([data-testid="stFileUploaderDropzoneInstructions"]) button::after {content:"Выбрать файлы";}
:is(.st-key-batch-dir,.st-key-batch-files) [data-testid="stFileUploaderDropzoneInstructions"]::after {content:"DOCX, до 15 МБ на файл";}
:is(.st-key-batch-dir,.st-key-batch-files,.st-key-batch-sheet) [data-testid="stFileUploaderDropzone"] {
  height: 7rem !important; min-height:7rem !important; max-height:7rem !important;
  overflow:auto; align-items:center;
}
.st-key-batch-list pre {font-family:"Courier New",monospace;white-space:pre-wrap;overflow-wrap:anywhere;}
.estimate {display:flex;align-items:baseline;gap:0.65rem;flex-wrap:wrap;}
.estimate strong {font:700 2.5rem "Courier New",monospace;color:#0056B8;}
.estimate span,.end-date {font:400 1rem/1.5 "Courier New",monospace;color:#212936;}
.end-date {border-top:1px solid #DADDE2;padding-top:1rem;margin-top:1rem;}
.end-date strong {display:block;font-size:1.35rem;}
</style>
<div class="case-label">ПРОЕКТНЫЙ ПРАКТИКУМ 2026 / Кейс 1. Петрович-ТЕХ</div>
""")
st.title("Прогноз срока и трудозатрат ИТ-инициативы")
st.write("Срок от начала работы до выкладки и суммарные трудозатраты.")
try:
    artifacts()
except (OSError, ValueError):
    st.error("Проверьте наличие и контрольные суммы файлов в models.")
    st.stop()

labels = {"team_performer":"Команды-исполнители", "lead_team":"Лидирующая команда",
          "Stream":"Направление инициатора", "client":"Заказчик",
          "performer":"Исполнитель", "Information System":"Информационные системы"}


@st.cache_data
def directory():
    data = load_catalog()
    return data, {name: options(data, name) for name in labels}


df, choices = directory()
BATCH, NEW, EXISTING, DEMO = "Несколько инициатив", "Новая инициатива", "Существующая инициатива", "Демонстрационный пример"
modes = [BATCH, NEW, EXISTING, DEMO]
mode = st.radio("Режим расчета", modes, horizontal=True)
left, right = st.columns([1.45, 1], gap="large")
key = None

@st.cache_data(show_spinner=False, max_entries=64)
def catalog_prediction(content, card, model_version):
    return web_prediction(content, card)


def session_read(name, file, parse):
    cached = st.session_state.get(name)
    if cached is None or cached[0] != file.file_id:
        cached = (file.file_id, parse())
        st.session_state[name] = cached
    return cached[1]


if mode != NEW:
    st.session_state.pop("parsed_doc", None)
    st.session_state.pop("parsed_history", None)
    st.session_state.pop("parsed_extra", None)

if mode == BATCH:
    from batch import show_batch
    show_batch(df, web_prediction)
    st.stop()
st.session_state.pop("batch_data", None)

bundled = False
content = None
card = {}
with left:
    if mode != NEW:
        if mode == EXISTING:
            raw = st.text_input("Идентификатор инициативы", placeholder="INITIATIVE-6205, 6205 или ссылка на Jira")
            key = lookup(raw)
            if raw and key not in df.index:
                st.warning("Инициатива не найдена в выгрузке. Проверьте номер или выберите режим «Новая инициатива».")
            if not raw:
                st.caption(f"В выгрузке {len(df)} инициатив. Введите номер и нажмите Enter.")
        else:
            key = "INITIATIVE-6004"
        if key in df.index:
            card = existing(df, key)
            st.subheader(key)
            st.write(card["Summary"])
            content = document(key)
            bundled = bool(content)
            if content:
                st.download_button("Скачать концепцию", content, key+".docx", on_click="ignore")
            else:
                st.info("Для этой инициативы нет концепции в каталоге. Загрузите исходный документ для расчета.")
                file = st.file_uploader("Концепция инициативы (DOCX)", type=["docx"], max_upload_size=15, key="doc-"+key)
                content = file.getvalue() if file else None
            with st.expander("Исходные данные инициативы", expanded=mode==EXISTING):
                for field, label in labels.items():
                    value = card[field] if card[field] != "unknown" else "Нет данных"
                    st.write(f"{label} · {value}")
                st.write(f"Дата начала реализации · {df.at[key, '_date_taken']:%d.%m.%Y %H:%M}")
                st.write(f"Количество инициатив за 30 дней · {card['n_initiatives_window']}")
    else:
        st.subheader("Данные инициативы")
        file = st.file_uploader("Концепция инициативы (DOCX)", type=["docx"], max_upload_size=15, key="new-doc")
        content = file.getvalue() if file else None
        token = hashlib.sha256(content or b"").hexdigest()
        detected = title = client = systems = ""
        if not file:
            st.session_state.pop("parsed_doc", None)
        if file:
            try:
                detected, title, client, systems = session_read("parsed_doc", file, lambda: concept(content))
            except Exception:
                st.error("Не удалось прочитать файл. Сохраните документ в формате DOCX.")
                content = None

        def load_upload(widget, cache):
            if not widget:
                st.session_state.pop(cache, None)
                return None
            try:
                table = session_read(cache, widget, lambda: read_history(widget))
            except Exception:
                st.error("Проверьте столбец Key, уникальность номеров на каждом листе и формат дат. Замените или удалите файл.")
                st.stop()
            missing = int(table["_date_taken"].isna().sum())
            if missing:
                st.caption(f"Записей без даты старта в файле — {missing}. Они дополнят сведения об инициативах, но не добавят стартов.")
            return table

        upload = st.file_uploader("Выгрузка инициатив для автозаполнения (необязательно)",
                                  type=["xls", "xlsx", "csv"], max_upload_size=60, key="history-file",
                                  help="Приложение найдет строку по номеру из концепции и дополнит историю стартов.")
        primary = load_upload(upload, "parsed_history")
        raw_id = st.text_input("Номер инициативы", detected, key="id-"+token,
                               help="Проверьте номер из концепции или укажите его вручную. Если номера еще нет, оставьте поле пустым.")
        ident = lookup(raw_id)
        if raw_id.strip() and not ident:
            st.error("Укажите номер инициативы или очистите поле номера.")
            st.stop()
        scope = token + (str(upload.file_id) if upload else "-base") + "-" + ident
        found = primary is not None and ident in primary.index
        if upload:
            if found:
                st.caption(f"{ident} найдена в выгрузке. Проверьте заполненные поля.")
            elif ident:
                st.info(f"{ident} нет в выгрузке. Проверьте номер. Даты других инициатив учтены в истории.")
            else:
                st.info("Укажите номер для автозаполнения из файла. Без номера инициатива считается новой.")
        stamp = primary.at[ident, "_date_taken"] if found else None
        known = stamp is not None and not pd.isna(stamp)
        if found and not known:
            st.info("В выгрузке нет даты начала этой инициативы. Укажите предполагаемую дату и проверьте время.")
        time_key = scope if known else "planned"
        start = st.date_input("Предполагаемая дата начала реализации", stamp.date() if known else date.today(),
                              format="DD.MM.YYYY", key="start-"+time_key)
        clock = st.time_input("Время начала", stamp.time() if known else time(0,0), step=60, key="time-"+time_key,
                              help="Если время неизвестно, используется начало выбранного дня.")
        if not start or clock is None:
            st.warning("Укажите дату и время начала реализации.")
            st.stop()
        moment = datetime.combine(start,clock)
        period = f"{moment-timedelta(days=30):%d.%m.%Y %H:%M} — {moment:%d.%m.%Y %H:%M}"
        st.subheader("История инициатив")
        frames = [df] if primary is None else [df, primary]
        def enough():
            return covers(df["_date_taken"], moment, *(f["_date_taken"] for f in frames[1:]))
        with st.expander("Загрузить дополнительную историю", expanded=not enough()):
            extra = st.file_uploader("История за недостающий период", type=["xls","xlsx","csv"],
                                     max_upload_size=60, key="extra-file")
            supplement = load_upload(extra, "parsed_extra")
            if supplement is not None:
                if not supplement["_date_taken"].notna().any():
                    st.error("В файле истории нет дат начала. Удалите или замените файл.")
                    st.stop()
                frames.insert(1, supplement)
        source = combine_histories(*frames) if len(frames)>1 else df
        lists = choices if len(frames)==1 else {
            k: sorted(set(v) | set(options(source, k)), key=str.casefold) for k,v in choices.items()}
        history = source["_date_taken"].dropna()
        for name, table in (("Встроенная история",df),("Выгрузка инициатив",primary),("Дополнительная история",supplement)):
            if table is not None:
                dates = table["_date_taken"].dropna()
                if len(dates):
                    st.caption(f"{name} · {dates.min():%d.%m.%Y %H:%M} — {dates.max():%d.%m.%Y %H:%M}")
                    if dates.dt.normalize().eq(dates).all():
                        st.caption("Все старты в 00:00. Без точного времени количество инициатив на границах периода может отличаться.")
        slot = f"{scope}-{moment}-{extra.file_id if extra else 'none'}"
        complete = enough()
        if not complete:
            st.info("Недостаточно данных за 30 суток. Нужный период — " + period +
                    ". Загрузите историю, введите число вручную или выберите медиану.")
            if extra or (upload and primary["_date_taken"].drop(index=ident,errors="ignore").notna().any()):
                complete = st.checkbox("Подтверждаю, что выгрузки содержат все старты за указанный период",key="ok-"+slot)
        with st.expander("Указать количество инициатив вручную", expanded=not complete):
            manual = st.number_input("Количество инициатив за 30 дней вручную", min_value=1,
                                 value=None, key="manual-"+slot,
                                 placeholder="При необходимости", help="Все команды, включая текущую инициативу один раз, без подзадач. Ручной ввод имеет приоритет.")
        count = manual
        typical = False
        if manual:
            st.caption(f"Введено вручную · {count}")
        elif complete:
            count = workload(history,moment,ident)
            st.caption(f"По истории · {count} с учетом текущей инициативы · {period}")
        else:
            typical = st.checkbox("Использовать типичную нагрузку — 31 инициатива за 30 суток",key="median-"+slot,
                                  help="Медиана обучающей выборки. Фактическая нагрузка за выбранный период неизвестна.")
            if typical:
                count = DEFAULT_LOAD

        defaults = {}
        if content:
            st.subheader("Сведения об инициативе")
            if ident:
                st.caption(f"{ident} · текущая инициатива учитывается один раз")
                if ident not in source.index:
                    st.caption("В выбранной истории нет такой записи.")
                else:
                    row = source.loc[ident]
                    available = {k:row[k].strip() for k in ["Summary",*labels]
                                 if row[k].strip().casefold() not in ("","unknown")}
                    if available and (found or st.checkbox("Заполнить из истории · "+ident,key="fill-"+scope)):

                        defaults = available
                        st.caption("Из истории получены поля — " + ", ".join(labels.get(k,"Название инициативы") for k in defaults))
                    elif not available:
                        st.caption("В записи есть только дата старта.")
            if title and "Summary" not in defaults:
                st.caption("Название из концепции можно изменить.")
            if client or systems:
                st.caption("Проверьте найденные сведения. Отметьте только подходящие значения. Они заменят данные из истории.")
            for field,value in [("client",client),("Information System",systems)]:
                if value:
                    st.text(labels[field]+" в концепции · "+value)
                    if field in defaults:
                        st.text("В выгрузках · "+defaults[field])
                    if st.checkbox("Использовать из концепции — "+labels[field].lower(),key=field+scope):
                        defaults[field] = value

        card = {"_date_taken": start.isoformat(), "n_initiatives_window": count}
        if content:
            card["Summary"] = st.text_input("Название инициативы",defaults.get("Summary",title),
                                           key="name-"+scope+defaults.get("Summary","")).strip() or "unknown"
        else:
            card["Summary"] = "unknown"
        def entry(field, col):
            opts = lists[field].copy()
            base = defaults.get(field,"")
            args = dict(placeholder="Выберите или введите значение",accept_new_options=True,
                        key=field+"-"+scope+"-"+base)
            if field in MULTI:
                vals = list(dict.fromkeys(matched(v,opts) for v in re.split("[,;]",base) if v.strip()))
                opts.extend(v for v in vals if v not in opts)
                return ", ".join(col.multiselect(labels[field],opts,default=vals,**args)) or "unknown"
            value = matched(base,opts)
            if value and value not in opts:
                opts.append(value)
            return col.selectbox(labels[field],opts,index=opts.index(value) if value else None,**args) or "unknown"
        if content:
            for field in ("client","Information System"):
                card[field] = entry(field,st)
        with st.expander("Дополнительные параметры"):
            cols = st.columns(2)
            for i,field in enumerate(k for k in labels if k not in card):
                card[field] = entry(field,cols[i%2])
        assumptions = []
        if card["Summary"] == "unknown":
            assumptions.append("название не указано")
        if card["team_performer"] == "unknown":
            assumptions.append("одна команда")
        if card["Information System"] == "unknown":
            assumptions.append("одна система")
        if typical:
            assumptions.append("31 инициатива за 30 дней по медиане обучающей выборки")

# single-hours-panel-v2
with right:
    with st.container(border=True, key="result", gap="xsmall"):
        st.subheader("Срок и трудозатраты")
        submit = st.button("Рассчитать", type="primary", width="stretch", disabled=not card)
        status = st.empty()
        signature = (mode, key, repr(sorted(card.items())), hashlib.sha256(content or b"").hexdigest(),
                     effort.version(), (ROOT / "checksums.txt").read_bytes())
        saved = st.session_state.get("single_forecast_v2")
        if submit or not saved or saved[0] != signature:
            st.session_state.pop("single_forecast_v2", None)
            saved = None

        def draw_forecast(hours, days, finish, busy=False):
            hv = "—" if hours is None else f"{hours:.2f}".replace(".", ",") + " ч"
            dv = ("Расчет…" if busy else "—") if days is None else f"{days:.2f}".replace(".", ",")
            end = finish.strftime("%d.%m.%Y") if finish else "—"
            # compact-hours-v3
            details = ""
            if not busy and days is not None and key and key in df.index:
                fact = float(df.at[key,"target"])
                delta = days - fact
                direction = "выше" if delta > 0 else "ниже"
                text = f"Прогноз {direction} факта на {abs(delta):.2f} дн.".replace(".", ",", 1) if abs(delta)>=0.005 else "Прогноз совпал с фактом"
                if fact and abs(delta)>=0.005:
                    text += f" ({abs(delta)/fact:.1%})".replace(".", ",")
                from html import escape
                split = df.at[key,"split"]
                note = SPLITS[split] + (" · Модель срока обучалась на этой инициативе." if split=="train" else "")
                details = (f'<div style="border-top:1px solid #DADDE2;margin-top:10px;padding-top:9px">'
                           f'<div>Фактический срок · {fact:g} дн.</div>'
                           f'<div style="margin-top:4px">{escape(text)}</div>'
                           f'<div style="color:#646b76;font-size:0.87rem;margin-top:6px">{escape(note)}</div></div>')
            status.html(f"""
                <div style="font:400 1rem/1.35 'Courier New',monospace;color:#212936">
                    <div>Прогноз трудозатрат</div>
                    <div class="estimate"><strong>{hv}</strong></div>
                    <div style="margin-top:6px">Срок реализации, календарных дней</div>
                    <div class="estimate"><strong>{dv}</strong></div>
                    <div class="end-date" style="margin-top:9px;padding-top:8px">Прогнозируемая дата завершения
                    <strong>{end}</strong></div>{details}
                </div>""")

        if submit:
            if not content or not card.get("_date_taken"):
                st.warning("Загрузите концепцию в формате DOCX и укажите дату начала реализации." if mode == NEW else "Загрузите концепцию в формате DOCX.")
            elif not card.get("n_initiatives_window"):
                st.warning("Укажите нагрузку в разделе «История инициатив».")
            else:
                status.write("Рассчитываем трудозатраты…")
                hours = effort.optional(card,content)
                draw_forecast(hours,None,None,True)
                days = finish = None
                try:
                    value = float(catalog_prediction(content,card,signature[-1]) if bundled else web_prediction(content,card))
                    if not math.isfinite(value) or value < 0:
                        raise ValueError("Недопустимый срок")
                    finish = date.fromisoformat(card["_date_taken"]) + timedelta(days=math.ceil(value))
                    days = value
                except Exception:
                    import logging
                    logging.exception("Ошибка прогноза срока")
                saved = (signature, hours, days, finish)
                st.session_state["single_forecast_v2"] = saved
        if not saved:
            draw_forecast(None,None,None)
        else:
            _, hours, days, finish = saved
            draw_forecast(hours,days,finish)
            if hours is None:
                st.warning("Не удалось рассчитать трудозатраты. Проверьте DOCX и комплект CatBoost.")
            if days is None:
                st.warning("Не удалось рассчитать срок. Проверьте DOCX и доступ к модели Wide & Deep.")
            if mode == NEW and assumptions:
                st.caption("Допущения для расчета — " + ", ".join(assumptions) + ".")
