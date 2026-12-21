import math
import hashlib
import re
from io import BytesIO
from docx import Document
from catalog import load_catalog, options, existing, document, lookup, parse_history, MULTI, SPLITS
from datetime import date, timedelta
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
.st-key-result button[kind="primary"] {min-height:60px;width:100%;background:#0056B8;color:white;}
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
.st-key-history-file [data-testid="stFileUploaderDropzoneInstructions"]::after {content:"CSV или XLS, до 60 МБ";}
.estimate {display:flex;align-items:baseline;gap:0.65rem;flex-wrap:wrap;}
.estimate strong {font:700 2.5rem "Courier New",monospace;color:#0056B8;}
.estimate span,.end-date {font:400 1rem/1.5 "Courier New",monospace;color:#212936;}
.end-date {border-top:1px solid #DADDE2;padding-top:1rem;margin-top:1rem;}
.end-date strong {display:block;font-size:1.35rem;}
</style>
<div class="case-label">ПРОЕКТНЫЙ ПРАКТИКУМ 2026 / Кейс 1. Петрович-ТЕХ</div>
""")
st.title("Расчет срока реализации ИТ-инициативы")
st.write("Оценка в календарных днях от начала работы до выкладки.")
try:
    artifacts()
except (OSError, ValueError):
    st.error("Проверьте наличие и контрольные суммы файлов в models.")
    st.stop()

# Медиана числа инициатив за 30 дней в обучающей выборке версии 1.0.
DEFAULT_LOAD = 31


def covers_period(history, start):
    return (not history.empty and history.min().date() <= start - timedelta(days=30)
            and history.max().date() >= start)


def concept_title(content):
    doc = Document(BytesIO(content))
    for paragraph in doc.paragraphs[:10]:
        line = paragraph.text.strip()
        match = re.match(r"^(?:INITIATIVE-\d+\s*[-–—]|Название инициативы\s*:)\s*(.+)", line, re.I)
        if match:
            return re.split(r"\.?\s*Источник концепции\s*:", match[1], maxsplit=1, flags=re.I)[0].strip()
        if line and paragraph.style and paragraph.style.name == "Title":
            return line
    return ""


labels = {"team_performer":"Команды-исполнители", "lead_team":"Лидирующая команда",
          "Stream":"Направление инициатора", "client":"Заказчик",
          "performer":"Исполнитель", "Information System":"Информационные системы"}


@st.cache_data
def directory():
    data = load_catalog()
    return data, {name: options(data, name) for name in labels}


df, choices = directory()
modes = ["Новая инициатива", "Существующая инициатива", "Демонстрационный пример"]
mode = st.radio("Режим расчета", modes, horizontal=True)
left, right = st.columns([1.45, 1], gap="large")
key = None

@st.cache_data(show_spinner=False, max_entries=64)
def catalog_prediction(content, card, model_version):
    return web_prediction(content, card)


bundled = False
content = None
card = {}
with left:
    if mode != modes[0]:
        if mode == modes[1]:
            raw = st.text_input("Идентификатор инициативы", placeholder="INITIATIVE-2832, 2832 или ссылка на Jira")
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
                file = st.file_uploader("Концепция инициативы (DOCX)", type=["docx"], key="doc-"+key)
                content = file.getvalue() if file else None
            with st.expander("Исходные данные инициативы", expanded=mode==modes[1]):
                for field, label in labels.items():
                    value = card[field] if card[field] != "unknown" else "Нет данных"
                    st.write(f"{label} · {value}")
                st.write(f"Дата начала реализации · {df.at[key, '_date_taken']:%d.%m.%Y %H:%M}")
                st.write(f"Количество инициатив за 30 дней · {card['n_initiatives_window']}")
    else:
        st.subheader("Данные инициативы")
        file = st.file_uploader("Концепция инициативы (DOCX)", type=["docx"], key="new-doc")
        content = file.getvalue() if file else None
        start = st.date_input("Предполагаемая дата начала реализации", date.today(), format="DD.MM.YYYY")
        token = hashlib.sha256(content or b"").hexdigest()
        title = ""
        if file:
            try:
                title = concept_title(content)
            except Exception:
                st.error("Не удалось прочитать документ. Проверьте, что файл открывается в Word, и сохраните его в формате DOCX.")
                content = None
        with st.expander("Дополнительные параметры", expanded=False):
            card = {"Summary": st.text_input("Название инициативы", value=title,
                    key=f"title-{token}", placeholder="Можно оставить пустым").strip() or "unknown"}
            if content and not title:
                st.caption("Название не найдено в документе. При желании введите его вручную.")
            a, b = st.columns(2)
            for i, (field, label) in enumerate(labels.items()):
                col = (a, b)[i % 2]
                args = dict(placeholder="Выберите или введите значение", accept_new_options=True,
                            key=f"{token}-{field}")
                if field in MULTI:
                    value = ", ".join(col.multiselect(label, choices[field], **args))
                else:
                    value = col.selectbox(label, choices[field], index=None, **args)
                card[field] = (value or "").strip() or "unknown"
            card["_date_taken"] = start.isoformat() if start else ""
            history = df["_date_taken"]
            st.caption("Если доступна полная история, приложение рассчитает количество инициатив автоматически. Введенное вручную число имеет приоритет.")
            upload = st.file_uploader("Обновить историю инициатив", type=["csv","xls"],
                                      max_upload_size=60, key="history-file",
                                      help="Все команды, без подзадач и текущей инициативы. Формат выгрузки описан в README.")
            confirmed = False
            if upload:
                try:
                    upload.seek(0)
                    history = parse_history(upload)
                except Exception:
                    st.warning("Не удалось прочитать выгрузку. Для расчета используется встроенная история.")
                else:
                    if start and not covers_period(history, start):
                        confirmed = st.checkbox("Выгрузка включает все инициативы за нужный период",
                                                key=f"complete-{upload.file_id}-{start}")
            automatic = None
            if start and (confirmed or covers_period(history, start)):
                automatic = int(history.dt.date.between(start - timedelta(days=30), start).sum()) + 1
            manual = st.number_input("Количество инициатив за 30 дней", min_value=1, value=None,
                                     key=f"manual-{token}-{start}",
                                     placeholder=str(automatic or DEFAULT_LOAD),
                                     help="Укажите число инициатив всех команд, включая текущую. Подзадачи не учитывайте")
            card["n_initiatives_window"] = manual or automatic or DEFAULT_LOAD
            if manual is None:
                st.caption(f"По истории с учетом текущей инициативы — {automatic}" if automatic else
                           "История не охватывает весь период. Используется медиана обучающей выборки — 31.")
        assumptions = []
        if card["Summary"] == "unknown":
            assumptions.append("название не указано")
        if card["team_performer"] == "unknown":
            assumptions.append("одна команда")
        if card["Information System"] == "unknown":
            assumptions.append("одна система")
        if manual is None and automatic is None:
            assumptions.append("31 инициатива за 30 дней по медиане обучающей выборки")

with right:
    with st.container(border=True, key="result"):
        st.subheader("Прогноз срока реализации")
        submit = st.button("Рассчитать срок", type="primary", width="stretch", disabled=not card)
        status = st.empty()
        if submit:
            if not content or not card.get("_date_taken"):
                status.warning("Загрузите концепцию в формате DOCX и укажите дату начала реализации." if mode == modes[0] else "Загрузите концепцию в формате DOCX.")
            else:
                status.write("Модель анализирует документ и рассчитывает срок…")
                try:
                    if bundled:
                        days = catalog_prediction(content, card, (ROOT / "checksums.txt").read_bytes())
                    else:
                        days = web_prediction(content, card)
                    if days < 0:
                        status.warning("Модель вернула отрицательный срок. Проверьте исходные данные.")
                    else:
                        finish = date.fromisoformat(card["_date_taken"]) + timedelta(days=math.ceil(days))
                        duration = f"{days:.2f}".replace(".", ",")
                        status.html(f"""
                            <div class="estimate"><strong>{duration}</strong>
                            <span>календарного дня</span></div>
                            <div class="end-date">Прогнозируемая дата завершения
                            <strong>{finish:%d.%m.%Y}</strong></div>
                        """)
                        if mode == modes[0] and assumptions:
                            st.caption("Допущения для расчета — " + ", ".join(assumptions) + ". Уточнить их можно в дополнительных параметрах.")
                        if key:
                            fact = float(df.at[key,"target"])
                            delta = days - fact
                            direction = "выше" if delta > 0 else "ниже"
                            text = f"Прогноз {direction} факта на {abs(delta):.2f} дн.".replace(".", ",", 1) if abs(delta)>=0.005 else "Прогноз совпал с фактом"
                            if fact and abs(delta)>=0.005:
                                text += f" ({abs(delta)/fact:.1%})".replace(".", ",")
                            st.divider()
                            st.write(f"Фактический срок · {fact:g} дн.")
                            st.write(text)
                            split = df.at[key,"split"]
                            st.caption(SPLITS[split] + (" · Модель обучалась на этой инициативе." if split=="train" else ""))
                except (BadZipFile, KeyError, ValueError, IndexError):
                    status.error("Проверьте содержимое DOCX и поля формы.")
                except OSError:
                    status.error("Проверьте доступ к ruBERT и файлам модели.")
