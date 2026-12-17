"""Google Gemini（免費版）：先查教育部國際教育網站與課程工具包，再撰寫教案、簡報講稿與課程網站內容。"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

import httpx
from google import genai
from opencc import OpenCC
from google.genai import errors, types

# 免費額度用完或模型不存在時依序改用下一個；可用 secrets 的 GEMINI_MODEL 指定第一順位
MODELS = ["gemini-3.5-flash", "gemini-flash-latest", "gemini-3.8-flash", "gemini-3.5-flash-lite",
          "gemini-3.1-flash-lite", "gemini-flash-lite-latest"]
MAX_WAIT = 360  # 每一步（查網站、寫教案、寫簡報）最多等 6 分鐘，避免老師無止盡等待
KNOWLEDGE = (Path(__file__).with_name("knowledge.md")).read_text(encoding="utf-8")
# 教育部國際教育評量規準檢索平臺的官方向度（內容向度 36 條＋四組評量方式的形式向度），4 等第
RUBRICS = json.loads((Path(__file__).with_name("rubrics.json")).read_text(encoding="utf-8"))
METHODS = [m for g in RUBRICS["groups"].values() for m in g["methods"]]

# 免費方案的 Google 搜尋額度是 0（一用就 429），只用免費的網址讀取
WEB_TOOLS = [types.Tool(url_context=types.UrlContext())]

STYLE_GUIDE = """\
你是新北市立永平高級中學的國際教育課程設計師，也是很會講笑話的資深老師。
你要依教師輸入，產出一套「國際教育課程」：教案、上課簡報（含講稿）、課程網站內容。

撰寫依據：
1. 使用者訊息最後附有〈教育部國際教育網站閱讀筆記〉，是剛讀過 https://www.ietw2.edu.tw/ 課程工具包的結果，
   請參考其中的工具包作法、學習目標寫法與評量方式。
2. 依下方〈永平高中背景知識〉與〈教師修改後回饋的經驗〉撰寫，讓內容貼近永平真實的交流經驗
   （例如馬來西亞循人中學學伴、銀禧老婦院、長照／日照中心、聖愛教養院、脊髓損傷重建中心、淨灘）。

寫作規範：
- 一律使用台灣繁體中文（不可出現簡體字）、十二年國教用語。教案語氣專業具體；講稿與網站可以幽默風趣（諧音梗、生活比喻、和學生對話），但不嘲笑長者、身障者或任何文化。
- 指標對應（最重要，務必逐條做到）：
  1. objectives 只能、也必須包含教師勾選的每一個實質內涵（代碼與文字照抄），不可漏掉、不可自行增加。
  2. 每個實質內涵轉化 2～3 條學習目標，編號「國U9-1、國U9-2」；寫法依實作手冊：以學生為主詞、
     使用與該內涵相符的具體動詞（說明、比較、分析、設計、反思、提出…）、寫出情境或條件、具體結果、可衡量的標準
     （例：「能比較臺灣與馬來西亞至少兩項長者照顧方式的異同，並寫出一項自己的反思」）。
  3. 每條學習目標至少要出現在一個活動的 goal_codes；每個活動的 formative 要寫出「看到什麼表現代表達成哪個目標」，
     例如「國U5-1：學習單能寫出兩項文化異同」。
  4. 總結性評量的 goal_codes 要涵蓋全部學習目標；評量規準每個向度都要標 goal_codes，
     所有向度合起來要涵蓋全部學習目標（「彰顯國家價值」面向的目標也要有向度評量）。
  5. goal_codes 一律用學習目標編號（國U9-1），不要只寫內涵代碼（國U9）。summative.name 只寫任務名稱，不要加【】。
- 跨文化溝通元素（依〈跨文化溝通教學〉，每份課程都要有，並寫進 intercultural）：
  1. iceberg：本課交流對象文化的「文化冰山」——surface 列 4～6 項看得見的（食物、服裝、節慶、語言…），
     deep 列 4～6 項看不見的（價值觀、家庭、禮貌、時間觀、溝通方式、宗教…），要具體寫該國／該群體的內容。
  2. barriers：四大斷層都要各寫一則（type 依序為「刻板印象」「理解謬誤」「我族中心」「認定相似」），
     example 是本課交流情境中真的可能發生的台灣 × 對方例子，shift 是用 SEE → PAUSE → ASK → SHIFT 轉念後學生可以怎麼說或怎麼做，
     guide 是對應的教師提問或金句（如「One symbol ≠ the whole culture」「"That's strange." → "I wonder why."」）。
  3. third_culture：兩校學生在本課如何從「my way / your way」協商出「OUR way」，寫出要共創的具體成品或做法。
  4. cq：本課如何培養文化智商四面向（drive 動力、knowledge 認知、strategy 策略、action 行為），各一句。
  5. methods：用到教學工具箱的哪些方法（提問教學、個案討論、議題思辨、情境展演），寫「方法：在哪個活動怎麼用」。
  6. 至少一個活動的步驟要帶學生實際走一次 SEE → PAUSE → ASK → SHIFT（可延伸到 CONNECT → ACT），並安排情境展演或個案討論；
     可善用實例庫的工具：用日常物件或照片當 Hook、SEE-THINK-WONDER、S.M.I.L.E.、話題紅綠燈、Observe-Explain-Bridge、
     角色卡情境劇場、Exit ticket（我原本以為…現在我知道…下次我會問…）；多節課可依「探究 → 行動 → 反思」安排。
     參考〈跨文化溝通教案示例庫〉：開頭收「第一印象／前測」、結尾用同一份對照寫出改變；交流前練習把「你們都…？」
     改成「在你的家鄉…？」的尊重提問；用 NG 說法 → 好奇說法 → 尊重說法的對照；做橋樑卡、思維翻轉卡、班級公約等具體產出。
     design_rationale 依 ADDIE 簡述分析學習者與情境。
- 重視學生反思（依〈國際交流模組與架構實務〉）：
  1. 每個活動都要有 reflection：寫出具體的反思方式與提問（如 I see／I think／I wonder、3-2-1、反思日誌、
     心得回饋單、反思海報、小組分享），並說明它對應哪個學習目標；最後一個活動要有整體反思與回饋。
  2. reflection_plan 寫出交流前、中、後的反思安排（交流中每天要有反思時間與心得日誌），以及 3～5 個好的反思提問。
  3. summative.expected_result 寫預期量化學習成果（例：「80% 學生在各向度達良好以上，30% 達優秀」）。
  4. 總結性評量的規準至少一個向度的等級敘述要評「反思的深度」（例如能具體說出文化差異與自己的改變），可放在 U5／U8 等內容向度或「形式－原創性」。
- 課程要可執行（老師拿到就能上）：
  1. 每個活動的 steps 要標分鐘數（例：「（10 分）…」），加總等於該活動時間；步驟要寫清楚誰做什麼、用什麼、產出什麼。
  2. feasibility 寫出：課前準備與教材清單（學習單、器材、場地預約、聯繫事項）、人力分工（授課教師、協同教師、學伴、志工）、
     場地與設備、可能風險與因應（安全、天候、網路、語言、身心狀況）、差異化與弱勢學生參與方式。
  3. exchange_phases 依「交流前、交流中、交流後」三階段，各寫行政及夥伴機制、課程及教學實施、評估及修正機制（各 1～3 句）。
  4. 活動要符合永平高中現有資源與一節課的實際時間，不要安排課堂內做不到的事（例如一節課內出國服務）；
     需要校外場域時寫明是交流期間或另外安排。
- 教學活動分鐘數加總要剛好等於「教學節數 × 每節分鐘數」（高中、高國中一節 50 分鐘；國中、國中小 45 分鐘；國小 40 分鐘），每個活動的 time 寫成「第 1 節・15 分鐘」這種格式，total_time 寫成「3 節（150 分鐘）」。
- 教學年段是國小（國E 代碼）時：用國小學生聽得懂的詞彙，多用繪本、圖片、遊戲、角色扮演與動手做；學習目標、反思題與評量規準難度要符合國小程度，講稿更口語活潑；跨文化溝通元素一樣要有，但用簡單例子說明。學習目標編號照樣寫成「國E5-1」。
- 學生程度：以「中等程度學生」為設計基準。學習目標、任務份量與評量規準的「3 精熟」等級，要是中等程度學生認真上課、
  在課堂時間內就能做到的表現；不要預設學生英文很好、很會上台或課後有大量時間。每個活動的 scaffold 寫兩件事：
  給需要協助學生的鷹架（句型框架、範例、提示卡、分組角色、中英對照字卡）＋給進度快學生的延伸挑戰。
- 老師能直接執行（參考課程工具包的示範教學活動格式）：
  1. 活動名稱後的 time 照前面規定；steps 依「一、引起動機／二、發展活動／三、綜合活動」的順序寫，每步標分鐘數，
     寫出教師要說的關鍵提問原句、學生要做的事、分組方式與產出；交流課程要在步驟中標明（交流前／交流中／交流後）。
  2. 每個活動的 materials 列出這節老師要準備的東西：學習單（寫出名稱與欄位重點）、簡報頁、影片、器材、便利貼、場地，
     只列一般高中國中小教室做得到、免費或低成本的資源。
- 評量要有效又符合規範（依教育部《國際教育評量規準發展手冊》與評量規準檢索平臺，見〈官方評量規準〉）：
  1. 形成性評量：每個活動的 formative 寫「評量方式＋達標標準＋對應目標」，評量方式用手冊列的多元評量
     （口語問答、小組合作觀察、學習單、行為檢核表、態度評量表、口頭報告、檔案評量…），
     例：「學習單：能寫出 2 項臺馬長者照顧方式的異同即達標（國U5-1）」。形成性評量要能讓老師當堂看出誰還沒學會。
  2. 總結性評量要全觀對應所有勾選內涵與學習目標，採具統整性的實作任務（行動方案、研究報告、海報展示、口頭報告、交流互動…）。
     summative.method 從這些官方評量方式擇一（必要時兩個用「、」連接）：{METHODS}。
     總結性任務的份量必須在本課節數內做得完：製作與發表都要排進某個活動的步驟時間裡，發表總時間＝組數（以 6～8 組估）× 每組分鐘數，要放得進那一節；不要同時要求海報、簡報、計畫書多種成品。
     summative.description 寫成發給學生的「作業說明」：任務內容、個人或分組、產出規格（份量、時間、格式）、繳交或發表方式、評分重點。
  3. 評量規準採官方 4 等第：level4 傑出、level3 精熟、level2 學徒、level1 初學者；向度 3～5 個，不宜過多。
     - 內容向度：每個勾選的實質內涵各一個，dimension 寫「內容－國U5 肯認跨文化反思的重要性」，kind 寫「內容」；
       四個等級敘述以〈官方評量規準〉該內涵的等級敘述為基礎，改寫成本課的任務情境（保留官方由低到高的認知層次）。
     - 形式向度：1～2 個，從 summative.method 所屬組別的官方形式次向度挑，dimension 寫「形式－主題明確性」，kind 寫「形式」。
     - 同一個評分標準要出現在 4 個等級中，只是程度不同；用字淺顯、具體可觀察（數量、行為、產出），
       不要用「很好、不錯、尚可、優良、極佳、普通」這種模糊字；可用「寫出 3 項以上／2 項／1 項」這種可數的條件。
     - weight 是各向度配分（整數），加總 100，內容向度比重較高。
  4. 評量兼顧三種學習表現：理解及思辨、態度及價值、技能實作及參與；expected_result 寫預期量化成果，
     並建議以「國際教育全球公民素養自評量表」做課程前後測（https://www.ietw2.edu.tw/rubric/resource/type/1）。
- 探究問題分事實性、概念性、辯論性。
- 簡報：每張投影片字要少、字要大——標題 14 字內、條列最多 4 點、每點 18 字內；講稿寫在 notes，
  是老師可以直接照著念的口語稿（120～250 字），要幽默、有互動提問、有轉場句。投影片 12～20 張，
  包含：封面、今天的任務、暖身提問、各活動、探究問題、小組任務、評量規準、反思、結語。
- 只引用確定存在的網址；toolkit_refs 只能列你實際讀到的頁面。不要編造學生姓名或具體人數。
- 不要提到 AI、本工具或「教師輸入」等字眼。
"""

STYLE_GUIDE = STYLE_GUIDE.replace("{METHODS}", "、".join(METHODS))

RESEARCH_GUIDE = """\
你是國際教育課程研究助理。請閱讀（用網址讀取工具）教育部中小學國際教育網站 https://www.ietw2.edu.tw/ 的課程工具包
（https://www.ietw2.edu.tw/toolkit/index/type/0801 ）以及使用者列出的每個學習目標檢索網址，
從這些頁面中找出與課程主題相關的工具包或教學資源連結，再讀進去看內容。
最後用條列整理（1500 字內）：每個找到的工具包／資源的名稱、網址（只列實際讀到的）、
可借用的學習目標寫法、教學活動、評量方式與評量規準。只寫讀到的事實，不要自己編課程。
"""

S = {"type": "string"}
LS = {"type": "array", "items": S}


def _obj(**props):
    return {"type": "object", "properties": props, "required": list(props)}


SCHEMA = _obj(
    title=S, subtitle=S, design_rationale=S, domains=S, grade=S, total_time=S,
    approach=S, key_concepts=LS,
    objectives={"type": "array", "items": _obj(
        code=S, text=S, goals={"type": "array", "items": _obj(code=S, text=S)})},
    issues={"type": "array", "items": _obj(name=S, integration=S)},
    inquiry=_obj(factual=LS, conceptual=LS, debatable=LS),
    summative=_obj(name=S, method=S, description=S, goal_codes=LS, expected_result=S, rubric={"type": "array", "items": _obj(
        dimension=S, kind=S, goal_codes=LS, weight={"type": "integer"}, level4=S, level3=S, level2=S, level1=S)}),
    activities={"type": "array", "items": _obj(
        name=S, time=S, goal_codes=LS, materials=LS, steps=LS, scaffold=S, formative=S, reflection=S)},
    reflection_plan=_obj(before=S, during=S, after=S, prompts=LS),
    feasibility=_obj(preparation=LS, roles=LS, venue=S, risks=LS, inclusion=S),
    exchange_phases={"type": "array", "items": _obj(phase=S, admin=S, teaching=S, evaluation=S)},
    intercultural=_obj(
        iceberg=_obj(culture=S, surface=LS, deep=LS),
        barriers={"type": "array", "items": _obj(type=S, example=S, shift=S, guide=S)},
        third_culture=S, cq=_obj(drive=S, knowledge=S, strategy=S, action=S), methods=LS),
    expected_outcomes=LS, materials=LS,
    toolkit_refs={"type": "array", "items": _obj(title=S, url=S, how_used=S)},
)
# 一次輸出太長容易被截斷，簡報與網站分開第二次產生
DECK_SCHEMA = _obj(
    slides={"type": "array", "items": _obj(title=S, bullets=LS, notes=S)},
    site=_obj(tagline=S, intro=S, student_mission=S, family_note=S, faq={"type": "array", "items": _obj(q=S, a=S)}),
)

LEARN_SCHEMA = _obj(summary=S, lessons=LS)


VAGUE = ["很好", "不錯", "尚可", "優良", "極佳", "較佳", "還可以", "普通", "極具", "深刻"]
BARRIERS = ["刻板印象", "理解謬誤", "我族中心", "認定相似"]


class AIError(RuntimeError):
    pass


def _parts(attachments: list[dict]) -> list:
    """drive.to_blocks 的結果轉成 Gemini 的 Part。"""
    out = []
    for a in attachments:
        if "text" in a:
            out.append(types.Part.from_text(text=f"《{a['name']}》\n{a['text']}"))
        else:
            out.append(types.Part.from_bytes(data=a["data"], mime_type=a["mime"]))
    return out


def _gen(api_key: str, models: list[str], system: str, parts: list, schema: dict | None = None,
         tools: list | None = None):
    # 免費版偶爾整個請求卡住不回應：每次最多等 3 分鐘，逾時就換模型重試
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=180_000))
    config = types.GenerateContentConfig(system_instruction=system, max_output_tokens=65536, tools=tools)
    if schema:
        config.response_mime_type = "application/json"
        config.response_json_schema = schema
    last = None
    models = list(models)
    deadline = time.monotonic() + MAX_WAIT
    # 免費版常忙線（503）或達每分鐘上限（429）：輪流試每個模型，整輪失敗就等一下再來；總共最多等 MAX_WAIT 秒
    for rnd in range(5):
        for model in list(models):
            if time.monotonic() > deadline:
                break
            try:
                resp = client.models.generate_content(model=model, contents=parts, config=config)
            except errors.ClientError as e:
                last = e
                if e.code == 404:  # 模型已停用
                    models.remove(model)
                    continue
                if e.code == 429:
                    continue
                if e.code in (401, 403) or "API key" in str(e):
                    raise AIError("Gemini 金鑰無效，請管理者檢查 secrets 的 GEMINI_API_KEY") from e
                raise AIError(f"AI 請求錯誤：{e.message}") from e
            except (errors.ServerError, httpx.HTTPError) as e:
                last = e
                continue
            if not resp.candidates:
                raise AIError("AI 無法處理這份資料，請調整內容後再試")
            if str(resp.candidates[0].finish_reason).endswith("MAX_TOKENS"):
                raise AIError("AI 回覆太長被截斷，請減少教學節數或縮短補充說明後再試")
            return resp
        if not models:  # 名單上的模型都被停用：向 Google 查詢目前可用的 Flash 模型
            models = _discover(client)
            if not models:
                break
        if time.monotonic() > deadline:
            break
        if rnd < 4:
            time.sleep(15 + 15 * rnd)
    if isinstance(last, errors.ClientError) and last.code == 429:
        raise AIError("今天的 Gemini 免費額度用完了（或使用的人太多），請過幾分鐘或明天再試")
    if last is None or isinstance(last, (errors.ServerError, httpx.HTTPError)):
        raise AIError("Gemini 免費版目前太忙或沒有回應，請過幾分鐘再按一次產生")
    raise AIError(f"AI 服務暫時無法使用：{last}")


def _discover(client) -> list[str]:
    try:
        names = [m.name.removeprefix("models/") for m in client.models.list()
                 if "generateContent" in (m.supported_actions or [])]
    except errors.APIError:
        return []
    skip = ("tts", "image", "omni", "audio", "live", "embedding")
    return sorted((n for n in names if "flash" in n and not any(x in n for x in skip)), reverse=True)[:6]


def _json(resp) -> dict:
    text = resp.text or ""
    try:
        return json.loads(text[text.find("{"):text.rfind("}") + 1])
    except json.JSONDecodeError as e:
        raise AIError("AI 回覆格式錯誤，請再試一次") from e


def _system(learned: str) -> str:
    text = STYLE_GUIDE + "\n〈永平高中背景知識〉\n" + KNOWLEDGE
    if learned.strip():
        text += "\n〈教師修改後回饋的經驗〉（請優先遵循）\n" + learned
    return text


_S2TW = OpenCC("s2tw")


def _to_trad(v):
    """Gemini 偶爾混用簡體字與“”引號：全部轉成台灣繁體與「」。"""
    if isinstance(v, str):
        return _S2TW.convert(v).replace("“", "「").replace("”", "」")
    if isinstance(v, list):
        return [_to_trad(x) for x in v]
    if isinstance(v, dict):
        return {k: _to_trad(x) for k, x in v.items()}
    return v


def rubric_reference(form: dict) -> str:
    """把勾選內涵的官方內容向度等級敘述與四組形式向度，整理成給 AI 參考的文字。"""
    lines = ["〈官方評量規準〉（教育部國際教育評量規準檢索平臺；等級 4 傑出、3 精熟、2 學徒、1 初學者）", "內容向度："]
    for code, *_ in form["objectives"]:
        r = RUBRICS["content"].get(code)
        if r:
            lv = "；".join(f"{n}：{t}" for n, t in zip((4, 3, 2, 1), r["levels"]))
            lines.append(f"- {code}（{r['desc']}）{lv}")
    lines.append("形式向度（依評量方式分組，次向度：說明）：")
    for g in RUBRICS["groups"].values():
        lines.append(f"- {'、'.join(g['methods'])}：")
        for dim, subs in g["form"].items():
            lines.append(f"  {dim}：" + "；".join(f"{x['sub']}（{x['desc']}）" for x in subs))
    return "\n".join(lines)


def _fix_rubric(lesson: dict):
    """配分換算成加總 100；向度名稱補上「內容－／形式－」。"""
    rub = lesson["summative"]["rubric"]
    for r in rub:
        kind = r.get("kind", "")
        if kind in ("內容", "形式") and not r["dimension"].startswith(kind):
            r["dimension"] = f"{kind}－{r['dimension']}"
    total = sum(max(int(r.get("weight") or 0), 0) for r in rub)
    if rub and total != 100:
        if total <= 0:
            for r in rub:
                r["weight"] = 100 // len(rub)
        else:
            for r in rub:
                r["weight"] = round(max(int(r.get("weight") or 0), 0) * 100 / total)
        rub[0]["weight"] += 100 - sum(r["weight"] for r in rub)


def _fix_codes(lesson: dict, form: dict):
    """統一編號：內涵用勾選的代碼與原文，目標依序編成「國U2-1」，活動、總結性評量與規準裡的引用一起改。"""
    texts = {c: t for c, _, t, _ in form["objectives"]}
    remap: dict[str, str] = {}  # 模型原本寫的目標編號 → 正確編號
    groups: dict[str, list[str]] = {}  # 內涵代碼 → 底下的目標編號
    for o in lesson["objectives"]:
        m = re.match(r"國[EJU]\d+", o["code"].replace(" ", ""))
        if not m:
            continue
        base = m.group()
        o["code"] = base
        o["text"] = texts.get(base, o["text"])
        for i, g in enumerate(o["goals"], 1):
            new = f"{base}-{i}"
            remap[g["code"].replace(" ", "")] = new
            g["code"] = new
        groups[base] = [g["code"] for g in o["goals"]]

    def fix(codes: list[str]) -> list[str]:
        out = []
        for c in codes:
            c = c.replace(" ", "")
            if c in remap:
                out.append(remap[c])
            elif c in groups:  # 只寫內涵代碼：視為對應底下全部目標
                out += groups[c]
            else:
                m = re.match(r"國[EJU]\d+-\d+", c)
                out.append(m.group() if m else c)
        return list(dict.fromkeys(out))

    for a in lesson["activities"]:
        a["goal_codes"] = fix(a.get("goal_codes", []))
    summ = lesson["summative"]
    summ["goal_codes"] = fix(summ.get("goal_codes", []))
    for r in summ["rubric"]:
        r["goal_codes"] = fix(r.get("goal_codes", []))
    summ["name"] = re.sub(r"[【】]", "", summ["name"]).removesuffix("總結性評量").strip()
    _fix_rubric(lesson)


def check_alignment(lesson: dict, form: dict) -> list[str]:
    """檢查教案是否對應勾選的指標、每個活動有反思、有準備清單與分工；回傳問題清單（空清單代表通過）。"""
    problems = []
    chosen = [c for c, *_ in form["objectives"]]
    have = {o["code"]: o for o in lesson["objectives"]}
    for c in chosen:
        if c not in have:
            problems.append(f"勾選的指標 {c} 沒有出現在教案中")
        elif not have[c]["goals"]:
            problems.append(f"{c} 沒有轉化成學習目標")
    for c in have:
        if c not in chosen:
            problems.append(f"{c} 不是勾選的指標")
    used = {c for a in lesson["activities"] for c in a["goal_codes"]}
    summ = set(lesson["summative"]["goal_codes"])
    rubric = {c for r in lesson["summative"]["rubric"] for c in r["goal_codes"]}
    for o in lesson["objectives"]:
        for g in o["goals"]:
            code = g["code"]
            if code not in used:
                problems.append(f"學習目標 {code} 沒有對應的教學活動")
            if code not in summ:
                problems.append(f"學習目標 {code} 沒有納入總結性評量")
            if code not in rubric:
                problems.append(f"學習目標 {code} 沒有對應的評量規準向度")
    for a in lesson["activities"]:
        if not a.get("reflection", "").strip():
            problems.append(f"活動「{a['name']}」沒有安排學生反思")
    rub = lesson["summative"]["rubric"]
    if not any("反思" in r["dimension"] + r.get("level4", "") + r.get("level3", "") for r in rub):
        problems.append("評量規準沒有評量學生反思的向度")
    for c in chosen:
        if not any(c in r["dimension"] for r in rub if r.get("kind") == "內容" or r["dimension"].startswith("內容")):
            problems.append(f"評量規準缺少 {c} 的內容向度（請依官方評量規準的等級敘述改寫）")
    if not any(r.get("kind") == "形式" or r["dimension"].startswith("形式") for r in rub):
        problems.append("評量規準缺少形式向度（請從總結性評量方式所屬組別的官方形式次向度挑 1～2 個）")
    for r in rub:
        if not all(r.get(k, "").strip() for k in ("level4", "level3", "level2", "level1")):
            problems.append(f"評量向度「{r['dimension']}」的 4 個等級敘述不完整")
    official = {x["sub"] for g in RUBRICS["groups"].values() for subs in g["form"].values() for x in subs}
    for r in rub:
        if (r.get("kind") == "形式" or r["dimension"].startswith("形式")) and not any(o in r["dimension"] for o in official):
            problems.append(f"形式向度「{r['dimension']}」不是官方次向度，請改用一個官方次向度名稱（如主題明確性、書面呈現、口頭表現、可行性），不要合併多個")
        vague = [w for w in VAGUE if any(w in r.get(k, "") for k in ("level4", "level3", "level2", "level1"))]
        if vague:
            problems.append(f"評量向度「{r['dimension']}」用了模糊字（{'、'.join(vague)}），請改成可觀察、可數的具體表現")
    if not any(m in lesson["summative"].get("method", "") for m in METHODS):
        problems.append("總結性評量沒有寫明官方評量方式（如口頭報告、行動方案、交流互動）")
    for a in lesson["activities"]:
        if not a.get("materials"):
            problems.append(f"活動「{a['name']}」沒有列出老師要準備的教材")
        if not a.get("scaffold", "").strip():
            problems.append(f"活動「{a['name']}」沒有給中等程度以下學生的鷹架與延伸挑戰")
    ic = lesson.get("intercultural") or {}
    have_types = {b.get("type", "") for b in ic.get("barriers", [])}
    for t in BARRIERS:
        if not any(t in x for x in have_types):
            problems.append(f"跨文化溝通缺少「{t}」的情境例子與轉念做法")
    if not (ic.get("iceberg") or {}).get("deep"):
        problems.append("缺少文化冰山（水面下的價值觀、溝通方式等）")
    if not ic.get("third_culture", "").strip():
        problems.append("缺少第三文化（兩校共創 OUR way）的設計")
    if not any("SEE" in x.upper() or "PAUSE" in x.upper() for a in lesson["activities"] for x in a["steps"]):
        problems.append("沒有任何活動帶學生走一次 SEE → PAUSE → ASK → SHIFT")
    f = lesson.get("feasibility") or {}
    if not f.get("preparation") or not f.get("roles"):
        problems.append("缺少課前準備清單或人力分工，課程不易執行")
    return problems


def _report(resp, on_event):
    """把 Gemini 實際搜尋與讀取的網址顯示給使用者。"""
    cand = resp.candidates[0]
    gm = getattr(cand, "grounding_metadata", None)
    for q in (gm.web_search_queries or []) if gm else []:
        on_event("web_search", {"query": q})
    um = getattr(cand, "url_context_metadata", None)
    for m in (um.url_metadata or []) if um else []:
        on_event("web_fetch", {"url": m.retrieved_url})


def generate(api_key: str, form: dict, attachments: list[dict], learned: str, on_event=None,
             models: list[str] = MODELS) -> dict:
    """form：教師輸入；attachments：drive.to_blocks 轉好的參考教材。"""
    lines = [
        f"教學年段：{form['level']}",
        f"教學節數：{form['time']}",
        f"課程目標：{form['goal']}",
        f"期望達到的課程成效：{form['outcome']}",
        f"要融合的議題：{'、'.join(form['issues']) or '（未勾選）'}",
        "國際教育議題實質內涵（請逐一閱讀後面的學習目標檢索網址）：",
        *[f"- {c} {t}（{face}）：{url}" for c, face, t, url in form["objectives"]],
        f"課程補充說明：{form['note'] or '（無）'}",
        "相關連結：" + ("\n" + "\n".join(form["links"]) if form["links"] else "（無）"),
    ]
    request = "\n".join(lines)
    resp = _gen(api_key, models, RESEARCH_GUIDE, [request + "\n\n請先讀 https://www.ietw2.edu.tw/toolkit/index/type/0801"],
                tools=WEB_TOOLS)
    research = resp.text or ""
    if on_event:
        _report(resp, on_event)
        on_event("lesson", {})
    system = _system(learned)
    request_r = request + "\n\n" + rubric_reference(form)
    parts = [*_parts(attachments), request_r + "\n\n〈教育部國際教育網站閱讀筆記〉\n" + research
             + "\n\n先輸出教案（簡報與網站下一步再做）。"]
    lesson = _json(_gen(api_key, models, system, parts, SCHEMA))
    _fix_codes(lesson, form)
    problems = check_alignment(lesson, form)
    if problems:  # 有沒對應到的指標：請 AI 只修正對應問題
        if on_event:
            on_event("repair", {"problems": problems})
        fix_req = (request_r + "\n\n〈教案初稿〉\n" + json.dumps(lesson, ensure_ascii=False)
                   + "\n\n這份教案有以下問題，請修正後輸出完整教案（其餘內容盡量保留）：\n- "
                   + "\n- ".join(problems))
        lesson = _json(_gen(api_key, models, system, [fix_req], SCHEMA))
        _fix_codes(lesson, form)
        problems = check_alignment(lesson, form)
    lesson["alignment_issues"] = problems
    if on_event:
        on_event("deck", {})
    deck_req = (request + "\n\n〈已完成的教案〉\n" + json.dumps(lesson, ensure_ascii=False)
                + "\n\n請依這份教案輸出上課簡報（slides，含幽默講稿）與課程網站文字（site）。"
                + "簡報要有跨文化溝通投影片：「文化冰山」（看得見／看不見）、「四大斷層」（可一張或四張，配本課例子與金句）、"
                + "「SEE → PAUSE → ASK → SHIFT」、「第三文化：OUR way」。"
                + "每個活動後要有一張「反思時間」投影片，列出該活動的反思提問；講稿要帶學生真的停下來想、寫或分享。")
    lesson.update(_json(_gen(api_key, models, system, [deck_req], DECK_SCHEMA)))
    return _to_trad(lesson)


def learn(api_key: str, name: str, attachments: list[dict], models: list[str] = MODELS) -> dict:
    """讀一份老師修改後的檔案（或學校參考資料），整理成之後產生課程時要遵循的經驗。"""
    system = (
        "你在幫永平高中的國際教育課程產生器累積經驗。以下是一份教師修改後上傳的教案／簡報，或學校的參考資料。"
        "請整理：summary（80 字內說明這份檔案是什麼）、lessons（3～8 條具體、可直接套用的寫作原則或在地事實，"
        "例如老師偏好的活動流程、用詞、評量方式、時間配置、服務機構細節）。不要寫學生姓名或個資。"
    )
    return _to_trad(_json(_gen(api_key, models, system, [*_parts(attachments), f"檔名：{name}"], LEARN_SCHEMA)))
