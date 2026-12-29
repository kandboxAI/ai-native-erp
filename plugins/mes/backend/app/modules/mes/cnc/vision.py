"""加工询价的视觉请求调度、图纸完整性核查与短时复用。"""

import hashlib
import re
import time
from collections import Counter, OrderedDict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from threading import Lock

from .cancellation import check_cancelled


# 文字层可能缺少形位符号，保留如 “0.2 A B C” 的数值和有序基准。
_DECIMAL = r"(?:\d+[.,]\d+|[.,]\d+|\d+)"
_MARK = re.compile(
    rf"(?P<sign>±|\+/-|[+−-](?=[ \t]*\d*[.,]\d)|(?<![\w.])[+−-](?=\d))[ \t]*(?P<value>{_DECIMAL})"
    rf"|(?<![\d.,])(?P<frame>0[.,]\d+)(?P<refs>(?:[ \t|｜,，]+[A-Z](?![A-Za-z0-9])){{1,4}})"
)
_CONTROL = re.compile(r"[⌖⏥⫽⊥⌓∥]|位置度|平面度|平行度|垂直度|轮廓度|粗糙度|未注公差|\bRa\s*\d", re.I)
_GENERAL = re.compile(r"未注公差|一般公差|公差表|TOLERANCES?\s+UNLESS|GENERAL\s+TOLERANCES?", re.I)
_FINISH = re.compile(r"粗糙度|\bROUGHNESS\b|\bR[az]\s*\d", re.I)


def _marks(text):
    for match in _MARK.finditer(text.replace("Ⓜ", " M ")):
        raw = (match["value"] or match["frame"]).replace(",", ".")
        value = raw.rstrip("0").rstrip(".") if "." in raw else raw
        if value.startswith("."):
            value = "0" + value
        if match["sign"]:
            sign = match["sign"].replace("+/-", "±").replace("−", "-")
            yield sign + value
        else:
            yield value + " " + " ".join(re.findall("[A-Z]", match["refs"]))


def drawing_checks(pages, result):
    """按全局页比对可读标注，不推断缺失的公差，不自动改写报价。"""
    checks = []
    for number, page in enumerate(pages, 1):
        facts = [f for f in result["facts"] if f["page"] == number]
        tolerances = [f["value"] for f in facts if f["key"] == "tolerance"]
        text = (page.get("text") or page.get("ocr_markdown") or "").strip()
        reasons = []
        if number in result["failed_pages"]:
            reasons.append("本页识别失败")
        elif not facts:
            reasons.append("本页没有提取到制造信息")
        misplaced = Counter()
        if not re.search(r"\d", text):
            reasons.append("缺少可核对的数字文字层，请对照原图检查公差")
        else:
            for pattern, label in ((_GENERAL, "未注公差"), (_FINISH, "粗糙度")):
                if pattern.search(text) and not any(pattern.search(v) for v in tolerances):
                    reasons.append(f"文字层含{label}提示，公差记录中未找到对应项")
            expected = Counter(_marks(text))
            actual = Counter(mark for value in tolerances for mark in _marks(value))
            requirements = Counter(mark for f in facts if f["key"] == "requirement"
                                   for mark in _marks(f["value"]))
            missing = expected - actual - requirements
            misplaced = (expected - actual) & requirements
            if misplaced:
                reasons.append(f"{misplaced.total()} 处标注仅在制造要求中匹配，请核对公差分类")
            if missing:
                examples = "、".join(list(missing)[:5])
                reasons.append(f"疑似漏项或基准不符，{missing.total()} 处标注未匹配（{examples}）")
            controls = len(_CONTROL.findall(text))
            if controls > len(tolerances):
                reasons.append(f"文字层有 {controls} 处形位或粗糙度提示，仅提取 {len(tolerances)} 条公差")
        if any(sum(1 for mark in _marks(value) if mark[0].isdigit() or mark.startswith("±")) > 1
               for value in tolerances):
            reasons.append("同一条公差含多组标注，请核对是否合并了不同特征或复合框层次")
        if not misplaced and any(f["key"] == "requirement" and (_CONTROL.search(f["value"]) or "±" in f["value"])
               and f["value"] not in tolerances for f in facts):
            reasons.append("制造要求中含公差线索，请检查是否已逐项列出")
        if any(number in issue.get("batch_pages", [issue["page"]]) for issue in result["evidence_issues"]):
            reasons.append("存在无效的图纸证据引用")
        if reasons:
            checks.append({"page": number, "reasons": reasons})
    return checks


def schedule(batches, run, workers):
    """动态接收失败批次拆出的单页，限制在途数，保留租户、日志和取消上下文。"""
    if workers == 1:
        for item in batches:
            check_cancelled()
            yield item, run(*item)
        return
    pending = {}
    pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="cnc-vision")
    cursor = 0
    try:
        while pending or cursor < len(batches):
            check_cancelled()
            while cursor < len(batches) and len(pending) < workers:
                item = batches[cursor]
                cursor += 1
                pending[pool.submit(copy_context().run, run, *item)] = item
            done, _ = wait(pending, timeout=0.5, return_when=FIRST_COMPLETED)
            for future in done:
                yield pending.pop(future), future.result()
    finally:
        pool.shutdown(wait=True, cancel_futures=True)


_cache = OrderedDict()
_lock = Lock()


def cache_key(scope, endpoint, payload):
    return scope, endpoint, hashlib.sha256(payload).digest()


def cached(key):
    with _lock:
        now = time.monotonic()
        for expired in [k for k, (until, _) in _cache.items() if until <= now]:
            del _cache[expired]
        if key in _cache:
            _cache.move_to_end(key)
            return _cache[key][1]
    return None


def remember(key, seconds, content):
    # 只缓存已验证的 JSON，不保存原图、密钥或工艺报价。
    if len(content.encode()) > 128 * 1024:
        return
    with _lock:
        _cache[key] = (time.monotonic() + seconds, content)
        _cache.move_to_end(key)
        while len(_cache) > 128:
            _cache.popitem(last=False)
