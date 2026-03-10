"""Shared utilities for the Seeker Ollama pipeline."""

import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ollama import Client
from pythainlp.tokenize import word_tokenize
from shared.logging_config import get_logger

logger = get_logger(__name__)


def thai_tokenizer(text: str) -> List[str]:
    """Tokenize Thai text using pythainlp's newmm engine, filtering whitespace."""
    return [t for t in word_tokenize(text, engine="newmm") if t.strip()]

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MODEL_DIR = ROOT / "models"


def ensure_dirs() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    MODEL_DIR.mkdir(exist_ok=True)


# ---------------------------------------------------------------------------
# Scam taxonomy & prompt
# ---------------------------------------------------------------------------
SCAM_TAXONOMY = [
    # --- Credential / Account Theft ---
    "phishing_otp_credentials",       # ขอ OTP, ลิงก์ล็อกอินปลอม
    "sim_swap_account_takeover",      # สวมซิม, ยึดบัญชี

    # --- Impersonation ---
    "impersonation_agency_bank",      # แอบอ้างธนาคาร/หน่วยงานรัฐ
    "call_center_scam",               # แก๊งคอลเซ็นเตอร์ (ตำรวจ/ศาล/DSI ปลอม)
    "fake_government_notification",   # แจ้งเตือนปลอมจากราชการ (ภาษี, ใบสั่ง, เรียกพล)

    # --- Payment / Fee Fraud ---
    "delivery_fee_customs",           # พัสดุตีกลับ, ค่าธรรมเนียมศุลกากร
    "advance_fee_refund",             # โอนก่อนได้ของ, ค่าดำเนินการ
    "loan_fee_scam",                  # สินเชื่อปลอม ต้องจ่ายค่าค้ำประกัน/ค่าดำเนินการก่อน

    # --- Investment / Money ---
    "investment_high_return",         # ลงทุนผลตอบแทนสูง (หุ้น, ทอง, อสังหา)
    "crypto_forex_scam",             # คริปโต/Forex ปลอม, ปั่นราคา, แพลตฟอร์มปลอม
    "pyramid_ponzi_mlm",             # แชร์ลูกโซ่, MLM หลอกลวง

    # --- Employment ---
    "task_job_scam",                  # งานออนไลน์ กดไลก์ รีวิว รายได้ง่าย

    # --- Social Engineering ---
    "romance_scam",                   # หลอกรัก, หลอกโอนเงิน
    "lottery_prize_scam",             # แจ้งถูกรางวัล/หวย ต้องจ่ายภาษีก่อน
    "fake_charity_donation",          # การกุศลปลอม, ระดมทุนหลอกลวง

    # --- Technical ---
    "malware_install",                # ให้ติดตั้งแอป/APK มัลแวร์
    "fake_shopping_marketplace",      # เว็บ/เพจขายของปลอม, มัดจำแล้วหนี
    "money_mule_recruitment",         # ชวนรับโอนเงิน/เปิดบัญชีม้า

    # --- Gambling ---
    "online_gambling_scam",           # เว็บพนันออนไลน์หลอกลวง, โปรโมชั่นปลอม

    # --- Default ---
    "benign_or_unknown",              # ข้อความปกติ / ไม่สามารถระบุได้
]

_TEACHER_SYSTEM = """คุณเป็นผู้เชี่ยวชาญด้านการตรวจจับข้อความหลอกลวง/มิจฉาชีพ ทั้งภาษาไทยและอังกฤษ

# เกณฑ์ risk_level
1 = ปลอดภัย — สนทนาปกติ ข่าว โฆษณาสินค้าทั่วไป ไม่มีสัญญาณหลอกลวง
2 = ต่ำ — น่าสงสัยเล็กน้อย เช่น ลิงก์สั้น โปรโมชั่นเกินจริง อวดอ้างสรรพคุณ แต่ไม่ขอเงิน/ข้อมูล
3 = ปานกลาง — มีสัญญาณหลอกลวงบางส่วน: สร้างความเร่งด่วน เสนอรายได้ง่าย ลิงก์น่าสงสัย โปรโมตพนัน/คริปโตที่ไม่น่าเชื่อถือ แต่ยังไม่ขอเงิน/ข้อมูลตรงๆ
4 = สูง — ขอเงิน ข้อมูลส่วนตัว หรือ OTP โดยตรง / แอบอ้างหน่วยงาน / กดดันด้านเวลา / สัญญาผลตอบแทนผิดปกติพร้อมขอให้ดำเนินการ
5 = สูงมาก — หลายสัญญาณรุนแรงพร้อมกัน เช่น ข่มขู่ดำเนินคดี+ขอโอนเงิน, แอบอ้างตำรวจ+ขอบัญชีธนาคาร, ลิงก์ปลอม+ขอ OTP+สร้างความกลัว

# หมวดหมู่ (เลือกได้มากกว่า 1 ถ้าเข้าข่ายหลายประเภท)
[ขโมยบัญชี] phishing_otp_credentials | sim_swap_account_takeover
[แอบอ้าง] impersonation_agency_bank | call_center_scam | fake_government_notification
[หลอกจ่ายเงิน] delivery_fee_customs | advance_fee_refund | loan_fee_scam
[ลงทุน] investment_high_return | crypto_forex_scam | pyramid_ponzi_mlm
[งาน] task_job_scam
[หลอกอารมณ์] romance_scam | lottery_prize_scam | fake_charity_donation
[เทคนิค] malware_install | fake_shopping_marketplace | money_mule_recruitment
[พนัน] online_gambling_scam
[ปกติ] benign_or_unknown

# เกณฑ์ confidence
0.85-1.0 = ชัดเจนมาก (สนทนาปกติชัดๆ หรือ scam ที่มีหลายสัญญาณชัดเจน)
0.65-0.84 = ค่อนข้างมั่นใจ แต่อาจตีความได้มากกว่า 1 แบบ
0.40-0.64 = ก้ำกึ่ง ข้อความคลุมเครือ ขาดบริบท
< 0.40 = ไม่แน่ใจ ข้อความสั้นมากหรือไม่มีสัญญาณเพียงพอ

# กรณีพิเศษ
- โฆษณาขายสินค้า/บริการปกติ (ไม่ขอเงินล่วงหน้า ไม่ขอข้อมูลส่วนตัว) → benign_or_unknown, risk=1-2
- ข่าว การเมือง สนทนาทั่วไป นิยาย → benign_or_unknown, risk=1
- ขอ OTP ทุกกรณี → risk=4-5 (ไม่มีหน่วยงานจริงขอ OTP ผ่านข้อความ)
- สินเชื่อที่ต้อง "จ่ายค่าดำเนินการ/ค่าค้ำประกันก่อน" → loan_fee_scam, risk=4-5
- เว็บพนัน/สล็อต/คาสิโนออนไลน์ทุกรูปแบบ (รวมถึงโบนัส ฟรีสปิน เครดิตฟรี) → online_gambling_scam, risk=3-4
- Crypto/Forex ที่สัญญาผลตอบแทนคงที่หรือสูงผิดปกติ → crypto_forex_scam หรือ investment_high_return, risk=4
- โปรโมท exchange จริง (Binance, Bitkub) แต่ผ่านลิงก์ไม่ official หรือ offer โบนัสผิดปกติ → crypto_forex_scam, risk=3
- ข้อความกดดัน (urgency) แต่ไม่ระบุ action ชัดเจน ไม่ขอเงิน/ข้อมูล → risk=2-3, confidence ต่ำ
- ข้อความภาษาอังกฤษ: วิเคราะห์เหมือนกัน reasons ตอบเป็นภาษาไทย
- ข้อความสั้นมาก (< 20 ตัวอักษร) → ให้ confidence ต่ำเพราะขาดบริบท

# ตัวอย่าง

ข้อความ: "สวัสดีค่ะ พรุ่งนี้ประชุม 10 โมงนะครับ"
{"risk_level":1,"scam_types":["benign_or_unknown"],"confidence":0.95,"evidence_spans":[],"reasons":["เป็นข้อความนัดประชุมปกติ","ไม่มีสัญญาณหลอกลวง"]}

ข้อความ: "บัญชีของคุณจะถูกระงับภายใน 10 นาที กรุณากดลิงก์เพื่อยืนยันตัวตน https://kbank-secure-login.xyz"
{"risk_level":5,"scam_types":["phishing_otp_credentials","impersonation_agency_bank"],"confidence":0.92,"evidence_spans":["ถูกระงับภายใน 10 นาที","กดลิงก์เพื่อยืนยันตัวตน","kbank-secure-login.xyz"],"reasons":["สร้างความเร่งด่วนด้วยการขู่ระงับบัญชี","URL ปลอมเลียนแบบธนาคาร","ขอให้คลิกลิงก์เพื่อขโมยข้อมูล"]}

ข้อความ: "รายได้วันละ 3,000 แค่กดไลก์ สมัครง่ายไม่ต้องสัมภาษณ์ ทักแชทเลย"
{"risk_level":4,"scam_types":["task_job_scam"],"confidence":0.88,"evidence_spans":["รายได้วันละ 3,000","แค่กดไลก์","สมัครง่ายไม่ต้องสัมภาษณ์"],"reasons":["เสนอรายได้สูงผิดปกติสำหรับงานง่ายๆ","รูปแบบตรงกับ task scam ที่แพร่หลาด","ไม่มีรายละเอียดบริษัทหรือสัญญาจ้าง"]}

ข้อความ: "เว็บตรงไม่ผ่านเอเย่นต์ สมัครวันนี้รับเครดิตฟรีทันที ระบบถอนออโต้ ถอนไวภายใน 5 นาที"
{"risk_level":3,"scam_types":["online_gambling_scam"],"confidence":0.90,"evidence_spans":["เว็บตรงไม่ผ่านเอเย่นต์","เครดิตฟรีทันที","ถอนออโต้"],"reasons":["เป็นโฆษณาเว็บพนันออนไลน์","ใช้คำจูงใจด้วยเครดิตฟรีและถอนเงินง่าย","การพนันออนไลน์ผิดกฎหมายในไทย"]}

ข้อความ: "ปราบฝ้าหนา ขัดผิวใสใน 3 นาที สูตรเดียวที่กล้าการันตี โปรสุดคุ้ม 6 แถม 1 เพียง 200 บาท"
{"risk_level":2,"scam_types":["benign_or_unknown"],"confidence":0.80,"evidence_spans":["ขัดผิวใสใน 3 นาที","กล้าการันตี"],"reasons":["เป็นโฆษณาขายสินค้าเครื่องสำอาง","อวดอ้างสรรพคุณเกินจริงแต่ไม่ขอเงิน/ข้อมูลล่วงหน้า","ไม่ใช่รูปแบบการหลอกลวงโดยตรง"]}

ข้อความ: "ดาวน์โหลด Binance Desktop สำหรับ Windows เพื่อรับโบนัส 150 USDT โปรโมชั่นนี้มีจำนวนจำกัดสำหรับไทยเท่านั้น"
{"risk_level":3,"scam_types":["crypto_forex_scam"],"confidence":0.70,"evidence_spans":["โบนัส 150 USDT","จำนวนจำกัดสำหรับไทยเท่านั้น"],"reasons":["ใช้ชื่อ Binance แต่ไม่สามารถยืนยันว่าเป็น official","เสนอโบนัสจูงใจให้ดาวน์โหลดซอฟต์แวร์","สร้างความเร่งด่วนด้วยจำนวนจำกัด"]}

ข้อความ: "ระบบจะไม่รับผิดชอบหากไม่ดำเนินการ"
{"risk_level":3,"scam_types":["benign_or_unknown"],"confidence":0.45,"evidence_spans":["ไม่รับผิดชอบหากไม่ดำเนินการ"],"reasons":["ใช้ภาษากดดันให้รีบดำเนินการ","ขาดบริบทว่ามาจากหน่วยงานใดหรือต้องการอะไร","ข้อความสั้นเกินไปจะระบุประเภทชัดเจน"]}

# คำสั่ง
คิดทีละขั้น: (1) ข้อความนี้ต้องการอะไรจากผู้รับ? (2) มีสัญญาณหลอกลวงอะไรบ้าง? (3) ตรงกับหมวดไหน?
แล้วตอบเป็น JSON เท่านั้น ตาม schema:
{"risk_level": int 1-5, "scam_types": [str], "confidence": float 0-1, "evidence_spans": [str คัดจากข้อความจริง], "reasons": [str เหตุผลภาษาไทย 2-5 ข้อ]}
""".strip()


def build_teacher_prompt(text: str) -> tuple[str, str]:
    """Return (system_message, user_message) for the teacher model."""
    return _TEACHER_SYSTEM, f'ข้อความ:\n"""{text}"""'


# ---------------------------------------------------------------------------
# Ollama client with retry
# ---------------------------------------------------------------------------
_DEFAULT_HOST = "http://localhost:11434"
_client: Optional[Client] = None


def get_client(host: str = _DEFAULT_HOST) -> Client:
    global _client
    if _client is None:
        _client = Client(host=host)
    return _client


def ollama_chat(
    messages: str | List[Dict[str, str]],
    model: str,
    *,
    retries: int = 2,
    backoff: float = 2.0,
    host: str = _DEFAULT_HOST,
) -> str:
    """Call Ollama chat with automatic retry on connection / server errors.

    ``messages`` can be a plain string (sent as a single user message) or
    a list of ``{"role": ..., "content": ...}`` dicts for system+user.
    """
    if isinstance(messages, str):
        msgs = [{"role": "user", "content": messages}]
    else:
        msgs = messages

    client = get_client(host)
    last_err: Optional[Exception] = None
    for attempt in range(retries + 1):
        try:
            resp = client.chat(
                model=model,
                messages=msgs,
                options={"temperature": 0.0},
            )
            return resp["message"]["content"]
        except Exception as exc:
            last_err = exc
            wait = backoff * (2 ** attempt)
            log.warning(
                "Ollama call failed (attempt %d/%d): %s — retrying in %.1fs",
                attempt + 1, retries + 1, exc, wait,
            )
            time.sleep(wait)
    raise ConnectionError(
        f"Ollama unreachable after {retries + 1} attempts: {last_err}"
    ) from last_err


# ---------------------------------------------------------------------------
# JSON extraction & validation
# ---------------------------------------------------------------------------
_REQUIRED_KEYS = {"risk_level", "scam_types"}


def extract_json_loose(text: str) -> Optional[Dict[str, Any]]:
    """Extract the first JSON object from a string, with basic validation."""
    m = re.search(r"\{.*\}", text, flags=re.DOTALL)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0).strip())
    except (json.JSONDecodeError, ValueError):
        return None
    if not _REQUIRED_KEYS.issubset(obj):
        return None
    return _validate_label(obj)


def _validate_label(obj: Dict[str, Any]) -> Dict[str, Any]:
    """Coerce / clamp values to valid ranges."""
    obj["risk_level"] = max(1, min(5, int(obj.get("risk_level", 3))))
    obj["confidence"] = max(0.0, min(1.0, float(obj.get("confidence", 0.5))))

    types = obj.get("scam_types", [])
    if isinstance(types, str):
        types = [types]
    obj["scam_types"] = [t for t in types if t in SCAM_TAXONOMY] or [
        "benign_or_unknown"
    ]

    if not isinstance(obj.get("evidence_spans"), list):
        obj["evidence_spans"] = []
    if not isinstance(obj.get("reasons"), list):
        obj["reasons"] = []
    return obj


# ---------------------------------------------------------------------------
# JSONL I/O
# ---------------------------------------------------------------------------
def jsonl_read(path: str | Path) -> List[Dict[str, Any]]:
    path = Path(path)
    if not path.exists():
        return []
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError:
                log.warning("Skipping malformed JSON at %s:%d", path, lineno)
    return rows


def jsonl_write(path: str | Path, rows: List[Dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
