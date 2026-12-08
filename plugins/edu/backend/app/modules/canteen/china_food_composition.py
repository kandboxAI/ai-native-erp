"""读取食物营养成分查询平台公布的单个食物条目。"""

import asyncio
import re
from decimal import Decimal
from unicodedata import normalize
from urllib.parse import urlsplit

from lxml import etree, html

from app.modules.llm_gateway.models import GatewaySearchRequest
from app.modules.llm_gateway.web_search import request_web_search

from .ingredient_evidence import REFERENCE_NUTRIENTS, as_reference, collect_candidates, prepare_source, reported_step, source_evidence
from .schemas import IngredientAnalysisResult

HOST = "nlc.chinanutri.cn"
SITE_NAME = "食物营养成分查询平台"
SITE_SEARCH = f"https://{HOST}/fq/FoodInfoQueryAction!queryFoodInfoList.do"
RELATED_FOOD_WARNING = "同名商品或不同规格，请核对实际采购品牌及加工状态"
DETAIL_PATH = re.compile(r"/fq/foodinfo/([1-9][0-9]{0,8})\.html")
QUANTITY = re.compile(r"([0-9]{1,9}(?:\.[0-9]+)?)\s*(kcal|kj|mg|μg|ug|g)", re.IGNORECASE)
FATTY_ACID_SHARE = re.compile(r"([0-9]{1,3}(?:\.[0-9]+)?)\s*%")
NUTRIENTS = {
    "能量": ("energy_kcal", "kcal"),
    "蛋白质": ("protein_g", "g"),
    "脂肪": ("fat_g", "g"),
    "碳水化合物": ("carbohydrate_g", "g"),
    "钙": ("calcium_mg", "mg"),
    "铁": ("iron_mg", "mg"),
    "锌": ("zinc_mg", "mg"),
    "维生素A": ("vitamin_a_ug", "μg"),
    "硫胺素": ("vitamin_b1_mg", "mg"),
    "核黄素": ("vitamin_b2_mg", "mg"),
    "维生素C": ("vitamin_c_mg", "mg"),
    "总膳食纤维": ("dietary_fiber_g", "g"),
    "钠": ("sodium_mg", "mg"),
    "钾": ("potassium_mg", "mg"),
    "镁": ("magnesium_mg", "mg"),
    "维生素E": ("vitamin_e_mg", "mg"),
    "α-TE": ("alpha_te_mg", "mg"),
    "饱和脂肪酸": ("saturated_fat_g", "g"),
    "单不饱和脂肪酸": ("monounsaturated_fat_g", "g"),
    "多不饱和脂肪酸": ("polyunsaturated_fat_g", "g"),
}


def food_key(value: str) -> str:
    return re.sub(r"[\W_]+", "", normalize("NFKC", value)).casefold()


def food_title_key(value: str) -> str:
    # 来源用方括号列出别名。仍保留圆括号内的产品形态。
    return food_key(re.sub(r"\[[^\[\]]+\]", "", normalize("NFKC", value)))


def _food_id(url: str) -> int | None:
    try:
        address = urlsplit(url)
        path = DETAIL_PATH.fullmatch(address.path)
        if address.scheme == "https" and address.netloc.lower() == HOST and path:
            return int(path[1])
    except ValueError:
        pass
    return None


def _read_nutrient(label: str, value: str) -> tuple[str, Decimal, Decimal] | None:
    definition = NUTRIENTS.get(normalize("NFKC", label).partition("(")[0].strip())
    if definition is None:
        return None
    field, expected_unit = definition
    content = normalize("NFKC", value).strip()
    if field in {"saturated_fat_g", "monounsaturated_fat_g", "polyunsaturated_fat_g"}:
        if share := FATTY_ACID_SHARE.fullmatch(content):
            amount = Decimal(share[1])
            return (field.removesuffix("_g") + "_pct", amount, reported_step(amount)) if amount <= 100 else None
    quantity = QUANTITY.fullmatch(content)
    if quantity is None:
        return None
    amount = Decimal(quantity[1])
    step = reported_step(amount)
    unit = quantity[2].lower().replace("ug", "μg")
    if unit == "kj" and field == "energy_kcal":
        amount, unit = amount / Decimal("4.184"), "kcal"
        step /= Decimal("4.184")
    if unit != expected_unit or amount >= Decimal("999999999"):
        return None
    return field, amount.quantize(Decimal("0.001")), step


def parse_food_detail(document: str) -> tuple[str, dict[str, Decimal], dict[str, Decimal]] | None:
    try:
        root = html.fromstring(document)
    except (etree.ParserError, ValueError):
        return None
    # 页面导航可能在食材标题前放置只含图片的 h1。
    headings = [heading.text_content().strip() for heading in root.xpath("//h1[normalize-space()]")]
    page_name = root.xpath("string((//title)[1])").strip().removesuffix(f"-{SITE_NAME}").strip()
    title = page_name if page_name in headings else headings[0] if len(headings) == 1 else ""
    if not title or not re.search(r"营养成分\s*\(\s*每\s*100\s*克\s*\)", normalize("NFKC", root.text_content())):
        return None
    for table in root.xpath("//table"):
        rows = [[cell.text_content().strip() for cell in row.xpath("./th|./td")] for row in table.xpath(".//tr")]
        if not any("项目" in row and "含量" in row for row in rows):
            continue
        nutrients = {}
        rounding_steps = {}
        for row in rows:
            # 第一列可由上一行的类型单元格跨行，项目左侧可能没有类型列。
            for label, value in zip(row[:2], row[1:3]):
                if measured := _read_nutrient(label, value):
                    field, amount, step = measured
                    if field in nutrients and nutrients[field] != amount:
                        return None
                    nutrients[field] = amount
                    rounding_steps[field] = step
        return (title, nutrients, rounding_steps) if nutrients else None
    return None


async def fetch_food_detail(client, food_id: int, category: str) -> IngredientAnalysisResult | None:
    url = f"https://{HOST}/fq/foodinfo/{food_id}.html"
    async with client.stream("GET", url) as response:
        if response.status_code == 404:
            return None
        response.raise_for_status()
        if response.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "text/html":
            return None
        body = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=16384):
            body.extend(chunk)
            if len(body) > 512 * 1024:
                return None
        parsed = parse_food_detail(body.decode(response.encoding or "utf-8", errors="replace"))
    if parsed is None:
        return None
    name, nutrients, rounding_steps = parsed
    additional = {key: amount for key, amount in nutrients.items() if key in REFERENCE_NUTRIENTS}
    nutrients = {key: value for key, value in nutrients.items() if key not in additional}
    return prepare_source(IngredientAnalysisResult(
        food_category=category,
        nutrient_source=f"中国食物成分表 · {food_id} · {url}",
        source_description=name[:256], source_url=url, additional_nutrients=additional,
        nutrients=nutrients,
        nutrient_evidence=source_evidence(url, "中国食物成分表", nutrients, rounding_steps=rounding_steps),
    ))


async def search_exact_food(client, name: str, category: str, *, include_related=False) -> IngredientAnalysisResult | None:
    """通过成分表站内搜索查同名条目，详情页负责校验计量口径和含量。"""
    response = await client.post(SITE_SEARCH, data={
        "categoryOne": 0, "categoryTwo": 0, "foodName": name, "pageNum": 1,
        "field": "foodName", "flag": 1,
    })
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("list"), list):
        raise ValueError("国内成分表站内检索结果格式无效")
    key = food_title_key(name)
    titles = {
        row[0]: food_title_key(row[2]) for row in payload["list"]
        if isinstance(row, list) and len(row) >= 3 and type(row[0]) is int and 0 < row[0] <= 999999999
        and isinstance(row[2], str)
    }
    ids = [identifier for identifier, title in titles.items() if title == key]
    related = [identifier for identifier, title in titles.items() if title != key and key in title][:3] if include_related and len(key) >= 2 else []
    if not related:
        return await _matching_details(client, ids, name, category)
    exact, *other = await asyncio.gather(
        _matching_details(client, ids, name, category),
        *(fetch_food_detail(client, identifier, category) for identifier in related),
        return_exceptions=True,
    )
    if isinstance(exact, BaseException):
        raise exact
    result = exact or IngredientAnalysisResult(food_category=category)
    for candidate in other:
        if isinstance(candidate, IngredientAnalysisResult) and key in food_title_key(candidate.source_description or ""):
            collect_candidates(result, as_reference(candidate, RELATED_FOOD_WARNING))
    return result if exact or result.candidates else None


async def search_food(client, settings, terms: str, category: str) -> IngredientAnalysisResult | None:
    request = GatewaySearchRequest(query=f"{terms} site:{HOST}")
    response = await request_web_search(client, settings.llm_gateway_search_base_url,
                                        settings.canteen_nutrition_search_api_key, request, need_content=False)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
        raise ValueError("联网搜索结果格式无效")
    ids = dict.fromkeys(_food_id(row["url"]) for row in payload["results"][:request.count]
                        if isinstance(row, dict) and isinstance(row.get("url"), str))
    return await _matching_details(client, ids, terms, category)


async def _matching_details(client, ids, terms: str, category: str) -> IngredientAnalysisResult | None:
    ids = [food_id for food_id in ids if food_id is not None]
    if len(ids) > 5:
        return IngredientAnalysisResult(food_category=category, message="国内成分表同名条目较多，请核对来源")
    results = await asyncio.gather(*(fetch_food_detail(client, food_id, category) for food_id in ids))
    matches = [result for result in results if result is not None and food_title_key(result.source_description or "") == food_title_key(terms)]
    if len(matches) > 1 and any(result.nutrients != matches[0].nutrients for result in matches[1:]):
        result = IngredientAnalysisResult(food_category=category, source_url=matches[0].source_url,
                                          source_description=matches[0].source_description,
                                          message="国内成分表有多个同名条目且数据不同，请核对来源")
    elif matches:
        result = matches[0]
    else:
        return None
    for match in matches:
        if match is not result:
            collect_candidates(result, match)
    return result
