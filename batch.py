"""Сопоставление концепций по Key. Результаты принадлежат текущему сеансу."""
import logging
import effort
import os
from datetime import datetime
from uuid import uuid4
from batch_input import upload
import math
import re
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

import pandas as pd
import streamlit as st

from catalog import FIELDS, lookup
from common_dataset_cleaning import normalize_card
from intake import DEFAULT_LOAD, combine_histories, concept, covers, read_history, workload


def match(files, sheet, keys):
    """Индексируем документы, затем выбираем их строго по списку из Excel."""
    wanted = set(keys)
    candidates = defaultdict(list)
    problems = {}
    for i, file in enumerate(files):
        name = Path(file.name).stem
        ids = set(re.findall(r"(?<![A-Z0-9])INITIATIVE-\d+(?![A-Z0-9])", name.upper()))
        if name.isdecimal():
            ids.add(lookup(name))
        if ids and ids.isdisjoint(wanted):
            continue
        if getattr(file, "read_error", ""):
            for k in ids & wanted:
                problems[k] = file.read_error
            continue
        try:
            key, title, _, _ = concept(file.getvalue())
        except Exception:
            for k in ids & wanted:
                problems[k] = "Файл получен, но не удалось разобрать DOCX"
            continue
        if key:
            ids.add(key)
        for k in ids & wanted:
            if len(ids) != 1:
                problems[k] = "В имени и документе указаны разные номера"
            else:
                candidates[k].append((i,title))

    indices, items, skipped = [], [], []
    for key in keys:
        choices = candidates[key]
        if len(choices) != 1:
            reason = "Несколько документов с одним номером" if choices else problems.get(key, "Документ не найден")
            skipped.append((key, reason))
            continue
        i, title = choices[0]
        title = sheet.at[key,"Summary"].strip() or title
        indices.append(i)
        items.append((key, f"{key} · {title}" if title else key, ""))
    return indices, items, skipped


# Медианы по 842 строкам dataset_train для текущей версии Wide & Deep.
DOC_MEDIANS = {
    "doc_n_words": 258, "doc_n_sections_filled": 3, "doc_n_reqs": 1,
    "doc_n_risks": 0, "doc_n_systems_mentioned": 1,
    "doc_req_avg_len": 98.5, "bert_score": 0.5,
}


def excel_prediction(card):
    from pipeline import predict
    month = pd.Timestamp(card["_date_taken"]).month
    row = {**card, **DOC_MEDIANS, "month": month, "quarter": (month - 1) // 3 + 1}
    return float(predict(normalize_card(pd.DataFrame([row])))[0])


def plan(files, sheet, keys, base):
    indices, items, skipped = match(files, sheet, keys)
    found = {item[0]: (i, item) for i, item in zip(indices, items)}
    problems = dict(skipped)
    source = combine_histories(base, sheet)
    order, rows = [], []
    for key in keys:
        if key in found:
            i, item = found[key]
        else:
            i = None
            reason = problems[key]
            title = source.at[key, "Summary"].strip()
            issue = "" if reason == "Документ не найден" else reason
            if not issue and not any(source.at[key, field].strip() for field in FIELDS):
                issue = "Выгрузка содержит только номер и дату. Добавьте сведения об инициативе."
            item = (key, f"{key} · {title}" if title else key, issue)
        order.append(i)
        rows.append(item)
    return order, rows


def forecast(files, items, base, sheet, starts, median, predict, progress):
    source = combine_histories(base, sheet)
    history = source["_date_taken"].dropna().copy()
    # Сначала вносим все запланированные старты, чтобы результат не зависел от порядка файлов.
    for key, _, issue in items:
        if key in starts and starts[key] is not None:
            history.loc[key] = pd.Timestamp(starts[key])
    values, issues, hours = [], [], []
    for i, (file, (key, label, issue)) in enumerate(zip(files, items), 1):
        progress(i, len(items))
        value = cost = None
        if not issue:
            start = history.loc[key]
            full = covers(base["_date_taken"], start, sheet["_date_taken"])
            if not full and not median:
                issue = "Нет полной истории за 30 суток"
            else:
                row = source.loc[key]
                card = {k: row[k].strip() or "unknown" for k in FIELDS}
                if card["Summary"] == "unknown" and " · " in label:
                    card["Summary"] = label.split(" · ", 1)[1]
                card["_date_taken"] = start.date().isoformat()
                card["n_initiatives_window"] = workload(history,start,key) if full else DEFAULT_LOAD
                cost = effort.optional(card, file.getvalue() if file is not None else None)
                if cost is None:
                    issues.append((key,"Не удалось рассчитать трудозатраты"))
                try:
                    days = (excel_prediction(card) if file is None
                            else float(predict(file.getvalue(), card)))
                    if not math.isfinite(days) or days < 0:
                        raise ValueError("Invalid prediction")
                    value = round(days,2)
                    if not full:
                        issues.append((key,"Применена медиана за 30 суток"))
                except Exception:
                    logging.exception("Ошибка прогноза по инициативе %s", i)
                    issue = "Не удалось рассчитать срок"
        values.append(value)
        hours.append(cost)
        if issue:
            issues.append((key,issue))
    return values, issues, hours


def result_csv(result):
    """Экспорт всех строк в порядке реестра, включая строки без прогноза."""
    return result.to_csv(index=False, sep=";", decimal=",", float_format="%.2f",
                         na_rep="", lineterminator="\r\n").encode("utf-8-sig")


def save_local(payload):
    folder = Path.home() / "Petrovich-results"
    if folder.is_symlink():
        raise OSError("Недопустимый каталог")
    folder.mkdir(mode=0o700, exist_ok=True)
    name = datetime.now().strftime("initiative_forecasts_%Y%m%d_%H%M%S_")
    path = folder / (name + uuid4().hex[:8] + ".csv")
    with path.open("xb") as stream:
        try:
            stream.write(payload)
            stream.flush()
        except OSError:
            path.unlink(missing_ok=True)
            raise
    return path


def excel_text(result):
    rows = [list(result.columns)]
    for row in result.itertuples(index=False,name=None):
        numbers = ["" if pd.isna(n) else f"{n:.2f}".replace(".",",") for n in row[1:-1]]
        rows.append([re.sub(r"[\r\n\t]+"," ",row[0]),*numbers,row[-1]])
    return "\n".join("\t".join(row) for row in rows)


def show_batch(base, predict):
    st.subheader("Расчет по нескольким инициативам")
    source = st.radio("Источник концепций", ["Из проекта", "Папка", "Отдельные файлы"], horizontal=True)
    state = upload(source)
    if source == "Папка":
        st.caption("Укажите в имени DOCX номер инициативы, например INITIATIVE-6205 или 6205.docx. Файлы без номера пропускаются.")
    if not state.get("done"):
        st.session_state.pop("batch_data", None)
        return
    files, sheet, keys = state["docs"], state["sheet"], state["keys"]
    if state["errors"]:
        st.warning(f"Не удалось загрузить файлов — {len(state['errors'])}. Если документы уже есть в проекте, выберите «Из проекта» и загрузите список повторно.")
        for file in files:
            if getattr(file, "read_error", "") and not re.search(r"INITIATIVE-\d+", Path(file.name).name, re.I):
                st.text(f"{Path(file.name).name} — {file.read_error}")
    signature = state["token"]
    state = st.session_state.get("batch_data", {})
    if state.get("signature") != signature:
        st.session_state.pop("batch_data", None)
        with st.spinner("Сопоставление концепций с выгрузкой…"):
            indices, items = plan(files, sheet, keys, base)
            state = dict(signature=signature, sheet=sheet, items=items, indices=indices)
            st.session_state.batch_data = state
    items, sheet = state["items"], state["sheet"]
    good = [key for key, _, issue in items if not issue]
    files = [files[i] if i is not None else None for i in state["indices"]]
    fallback = [key for file, (key, _, issue) in zip(files, items) if file is None and not issue]
    skipped = [(key, issue) for key, _, issue in items if issue]
    st.write(f"Инициатив в списке — {len(items)} · С DOCX — {len(good)-len(fallback)} · "
             f"Без DOCX — {len(fallback)} · Пропущено — {len(skipped)}")
    if fallback:
        with st.expander(f"Инициативы без концепции ({len(fallback)})"):
            st.caption("Для прогноза срока используются медианы признаков документа, для трудозатрат признаки документа заполнены нулями.")
            st.text("\n".join(fallback))
    if skipped:
        with st.expander(f"Пропущенные инициативы ({len(skipped)})", expanded=True):
            st.text("\n".join(f"{key} — {reason}" for key, reason in skipped))
    if not good:
        return
    labels = [label for _,label,_ in items]
    missing = [k for k in good if pd.isna(sheet.at[k,"_date_taken"])]
    starts = {}
    if missing:
        scope = sha256(repr(signature).encode()).hexdigest()
        names = {key: label for key, label, issue in items if not issue}
        st.subheader("Дата начала реализации")
        if len(missing) == 1:
            individual = missing
            common = None
        else:
            st.caption(f"В выгрузке отсутствуют даты начала для {len(missing)} инициатив. Укажите общую дату или заполните даты по отдельности.")
            common = st.date_input("Общая дата для инициатив без даты начала", value=None,
                                   format="DD.MM.YYYY", key="common-"+scope)
            individual = st.multiselect("Инициативы с отдельной датой начала", missing,
                                        format_func=names.get, key="individual-"+scope,
                                        placeholder="Выберите инициативы, если даты различаются")
        starts = dict.fromkeys(missing, common)
        for key in individual:
            starts[key] = st.date_input(names[key], value=None, format="DD.MM.YYYY",
                                        key="planned-"+scope+"-"+key)
        remaining = sum(d is None for d in starts.values())
        if remaining:
            st.caption(f"Осталось указать даты начала — {remaining}")
    incomplete = [key for key in good
                  if (day := starts.get(key, sheet.at[key, "_date_taken"])) is not None
                  and not covers(base["_date_taken"], pd.Timestamp(day), sheet["_date_taken"])]
    if incomplete:
        st.warning(f"Не хватает истории за 30 суток для {len(incomplete)} инициатив. "
                   "Дополните выгрузку или выберите медиану, иначе эти строки останутся без прогноза.")
    median = st.checkbox(f"При нехватке истории за 30 суток использовать медиану — {DEFAULT_LOAD} инициатива")
    settings = (tuple(starts.items()), median, effort.version())
    if state.get("settings") != settings:
        state.pop("result", None)
    if st.button("Рассчитать", type="primary", disabled=not good or None in starts.values()):
        bar = st.progress(0)
        def progress(i,total):
            bar.progress((i-1)/total, text=f"Обработка инициативы {i} из {total}")
        state["result"] = forecast(files,items,base,sheet,starts,median,predict,progress)
        state["settings"] = settings
        bar.empty()
    if "result" not in state:
        return
    values, issues, hours = state["result"]
    column = "Прогноз срока реализации, календарных дней"
    st.subheader("Результаты расчета")
    sources = ["Пропущено" if issue else "Выгрузка без DOCX" if file is None else "Выгрузка + DOCX"
               for file, (_, _, issue) in zip(files, items)]
    result = pd.DataFrame({"Инициатива": labels, column: pd.array(values, dtype="Float64"),
                           effort.COLUMN: pd.array(hours,dtype="Float64"), "Источник данных": sources})
    st.caption(f"Рассчитано сроков — {result[column].count()} из {len(result)}")
    st.caption(f"Рассчитано оценок трудозатрат — {result[effort.COLUMN].count()} из {len(result)}")
    payload = result_csv(result)
    if os.getenv("PETROVICH_LOCAL_EXPORT") == "1":
        if st.button("Сохранить CSV на компьютере", key="local_export"):
            try:
                path = save_local(payload)
            except OSError:
                st.error("Не удалось записать CSV в домашнюю папку. Скопируйте таблицу для Excel.")
            else:
                st.success(f"Файл сохранен в {path}")
    else:
        st.download_button(
            "Скачать результаты в CSV", payload,
            file_name="initiative_forecasts.csv", mime="text/csv;charset=utf-8",
            on_click="ignore", key="batch_export",
        )
    with st.expander("Скопировать таблицу для Excel"):
        st.caption("Выделите текст в поле (⌘A), скопируйте (⌘C) и вставьте в ячейку A1 (⌘V).")
        st.text_area("Данные с заголовками", excel_text(result), height=130,
                     key="tsv-" + sha256(payload).hexdigest())
    # Убираем дублирующую кнопку встроенного экспорта.
    st.html("""<style>
    button[data-testid="stBaseButton-elementToolbar"][aria-label="Download as CSV"] {display:none!important}
    </style>""")
    st.dataframe(result, key="forecast_table", hide_index=True, width="stretch",
                 column_config={effort.COLUMN:st.column_config.NumberColumn(format="%.2f"), column:st.column_config.NumberColumn(format="%.2f", width=365)})
    load_count = sum(reason == "Применена медиана за 30 суток" for _, reason in issues)
    if load_count:
        st.caption(f"Для {load_count} строк использована медиана количества инициатив за 30 суток ({DEFAULT_LOAD}).")
        issues = [(key, reason) for key, reason in issues if reason != "Применена медиана за 30 суток"]
    if issues:
        with st.expander(f"Замечания по инициативам ({len(issues)})", expanded=True):
            for name, reason in issues:
                st.text(f"{name} — {reason}")
