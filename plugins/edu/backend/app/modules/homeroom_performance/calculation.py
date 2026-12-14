from decimal import Decimal, ROUND_HALF_UP
from app.modules.homeroom_ledger.items import ITEMS
BASE = Decimal("100")
QUANT_WEIGHT = Decimal("0.6")
ROUTINE_WEIGHT = Decimal("0.4")
def rounded(value):
    return Decimal(value).quantize(Decimal("0.01"),rounding=ROUND_HALF_UP)

def grade_by_rank(rank, count, a_count=2, c_count=2):
    """按名次切档。A 从高到低占名额，C 从末尾占名额，其余为 B。人数不够时先满足 A。"""
    total = max(int(count or 0), 0)
    a_slots = min(max(int(a_count or 0), 0), total)
    c_slots = min(max(int(c_count or 0), 0), total - a_slots)
    if a_slots and rank <= a_slots:
        return "A"
    if c_slots and rank > total - c_slots:
        return "C"
    return "B"

def calculate(rows, aggregates, quotas=None):
    scores={}
    for row in rows:
        parts=aggregates.get((row.org_id,row.class_id),{})
        quant=rounded(BASE+sum((v for (bucket,_),v in parts.items() if bucket=="quant"),Decimal(0)))
        routine=rounded(BASE+sum((v for (bucket,_),v in parts.items() if bucket=="routine"),Decimal(0)))
        qs,rs=rounded(quant*QUANT_WEIGHT),rounded(routine*ROUTINE_WEIGHT)
        scores[row.id]={"quant_raw":float(quant),"routine_raw":float(routine),"quant_score":float(qs),"routine_score":float(rs),"total":float(qs+rs)}
    groups={}
    for row in rows: groups.setdefault((row.org_id,row.month,getattr(row,"category","unassigned")),[]).append(row)
    for group in groups.values():
        group.sort(key=lambda r:(-scores[r.id]["total"],r.class_no,str(r.class_id)))
        org_id, category = group[0].org_id, getattr(group[0],"category","unassigned")
        a_count, c_count = (quotas or {}).get((org_id, category), (quotas or {}).get(org_id, (2, 2)))
        for rank,row in enumerate(group,1):
            scores[row.id].update(rank=rank, grade=grade_by_rank(rank, len(group), a_count, c_count), cohort_count=len(group))
    return scores

def item_scores(parts):
    result={}
    for bucket,fields in ITEMS.items():
        result[bucket]=[{"key":key,"label":label,"score":float(parts.get((bucket,key),Decimal(0)))} for key,label in fields]
        if (bucket,"") in parts: result[bucket].append({"key":"","label":"未分项","score":float(parts[(bucket,"")])})
    return result
