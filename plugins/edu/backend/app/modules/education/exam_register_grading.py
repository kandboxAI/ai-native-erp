"""班级科目的等级范围；与整班录分使用相同的0.1分精度。"""
from decimal import Decimal, ROUND_HALF_UP


def effective_rules(subject, data):
    custom=[r for r in data.get('level_rules',[]) if r.class_subject_id==subject.id]
    if custom:return sorted(custom,key=lambda r:r.min_score)
    from types import SimpleNamespace
    defaults=sorted(data.get('default_rules',[]),key=lambda r:r.min_score)
    lower=[(Decimal(str(r.min_score))*subject.full_score/100).quantize(Decimal('.1'),rounding=ROUND_HALF_UP) for r in defaults]
    return [SimpleNamespace(level_code=r.level_code,level_label=getattr(r,'level_label',None) or r.level_code,
        min_score=lower[i],max_score=lower[i+1]-Decimal('.1') if i+1<len(defaults) else subject.full_score) for i,r in enumerate(defaults)]


def score_level(score,subject,data):
    if score is None:return None
    return next((r.level_code for r in effective_rules(subject,data) if r.min_score<=score<=r.max_score),None)


def rules_payload(subject,data):
    return [dict(level_code=r.level_code,level_label=r.level_label,min_score=float(r.min_score),max_score=float(r.max_score)) for r in effective_rules(subject,data)]
