"""Подготовка 40 признаков и прогноз. Время начала указывается без часового пояса."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
from catboost import CatBoostRegressor
from .build_features_catboost import (CatSingleCategoryEncoder, CatMultiCategoryEncoder,
                                     transform_features_catboost)
DOC = ('doc_n_paras doc_n_tables doc_n_words doc_n_headings doc_heading_avg_len '
       'doc_section_coverage doc_section_fill_ratio doc_section_text_len doc_n_sections_filled '
       'doc_n_reqs doc_n_reqs_p1 doc_req_avg_len doc_n_stakeholders doc_n_risks doc_risk_strong_share '
       'doc_opt_text_len doc_n_systems_mentioned doc_n_jira_links doc_n_conf_links '
       'doc_n_initiative_refs doc_n_instructions').split()
CATS='lead_team Stream performer_cat team_cat client_cat sys_cat'.split()
FEATURES=['lead_team','Stream','is_multiteam','is_multi_system']+DOC+(
    ' month quarter dayofweek n_initiatives_window performer_cat performer_share performer_bucket '
    'team_cat team_share team_bucket client_cat client_share client_bucket sys_cat n_systems').split()
DATE='Дата взятия в работу'
H='Трудозатраты (в часах)'
def dates(s):
    v=pd.to_datetime(s,format='%d/%b/%y %H:%M',errors='coerce')
    return v.fillna(pd.to_datetime(s.where(v.isna()),format='mixed',dayfirst=True,errors='coerce'))
def prepare(rows,docs):
    x=rows[['Key']].copy()
    for col,name in [('Аналитик ини / исполнитель задачи','performer'),('Команда исполнитель','team_performer'),
                     ('Заказчик','client'),('Лидирующая команда','lead_team'),('Stream инициатор','Stream'),
                     ('Information System','Information System')]:
        v=rows.get(col,pd.Series(index=rows.index,dtype=str)).fillna('').astype(str).str.strip().str.replace(r'\s+',' ',regex=True)
        if name=='Information System':
            x[name]=v.map(lambda s:[t.strip() for t in s.split(',') if t.strip()] if s!='unknown' else [])
        else:
            x[name]=v.replace('','unknown').str.casefold()
    x['is_multiteam']=x.team_performer.str.contains(',').astype(int)
    x.loc[x.is_multiteam==1,'team_performer']='multiteam'
    x['is_multi_system']=(x['Information System'].map(len)>1).astype(int)
    dt=dates(rows[DATE])
    if dt.isna().any(): raise ValueError('Укажите дату начала для каждой инициативы')
    x['month'],x['quarter'],x['dayofweek']=dt.dt.month,dt.dt.quarter,dt.dt.dayofweek
    x['n_initiatives_window']=rows['n_initiatives_window'].astype(int)
    x=x.join(docs.set_index('Key')[DOC],on='Key',validate='many_to_one')
    x[DOC]=x[DOC].fillna(0.)
    return x
def matrix(x,enc):
    return transform_features_catboost(x,enc,CATS)[0][FEATURES]
class Hours:
    def __init__(self,folder=None):
        root=Path(folder) if folder else Path(__file__).parent/'model'
        info=json.loads((root/'manifest.json').read_text(encoding="utf-8"))
        self.model=CatBoostRegressor().load_model(str(root/'model.cbm'))
        if (info["features"] != FEATURES or self.model.feature_names_ != FEATURES
            or info["cat_features"] != CATS or self.model.get_cat_feature_indices()!=[FEATURES.index(c) for c in CATS]
            or self.model.get_all_params()["loss_function"] in {"MultiRMSE","Logloss","CrossEntropy"}):
            raise ValueError("Схема модели CatBoost изменилась")
        self.enc=[]
        for e in json.loads((root/'encoders.json').read_text(encoding="utf-8")):
            obj=CatSingleCategoryEncoder(e['col'],e['prefix'],e['share_thresholds'])
            obj.share_map_=e['share_map_']
            obj.default_share_=e['default_share_']
            self.enc.append(obj)
        self.enc.append(CatMultiCategoryEncoder())
    def predict(self,rows,docs):
        import hashlib
        x=prepare(rows,docs)
        # Справочники частот хранятся по хешам. Категории самой модели остаются исходными.
        for enc in self.enc[:-1]:
            raw=x[enc.col].copy()
            x[enc.col]=raw.map(lambda v:hashlib.sha256(v.encode("utf8")).hexdigest())
            x=enc.transform(x)
            x[enc.prefix+"_cat"]=raw
        features=matrix(x,self.enc[-1:])
        y=np.asarray(self.model.predict(features),dtype=float)
        if y.shape!=(len(features),) or not np.isfinite(y).all() or (y<0).any():
            raise ValueError("Некорректный результат прогноза часов")
        return y
