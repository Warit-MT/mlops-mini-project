"""
Feed Risk Assessment Algorithm

ML-based risk classification using trained joblib models (student_level / student_type).
"""

import numpy as np
from joblib import load

from shared.logging_config import get_logger
from shared.model import MODEL_DIR, thai_tokenizer  # noqa: F401 — needed for joblib unpickle


logger = get_logger(__name__)

SCAM_TYPE_REASONS: dict[str, str] = {
    "advance_fee_refund": "พบสัญญาณหลอกจ่ายค่าธรรมเนียมล่วงหน้าหรือคืนเงินปลอม",
    "benign_or_unknown": "ไม่พบสัญญาณหลอกลวง",
    "crypto_forex_scam": "พบสัญญาณหลอกลวงเกี่ยวกับคริปโตหรือ Forex",
    "delivery_fee_customs": "พบสัญญาณหลอกค่าส่งพัสดุหรือค่าศุลกากร",
    "fake_charity_donation": "พบสัญญาณการกุศลปลอมหรือระดมทุนหลอกลวง",
    "fake_government_notification": "พบสัญญาณแจ้งเตือนปลอมจากหน่วยงานราชการ",
    "impersonation_agency_bank": "พบสัญญาณแอบอ้างเป็นธนาคารหรือหน่วยงานรัฐ",
    "investment_high_return": "พบสัญญาณหลอกลงทุนผลตอบแทนสูง",
    "loan_fee_scam": "พบสัญญาณสินเชื่อปลอม หลอกจ่ายค่าดำเนินการ",
    "lottery_prize_scam": "พบสัญญาณหลอกถูกรางวัลหรือลอตเตอรี่",
    "money_mule_recruitment": "พบสัญญาณชวนรับโอนเงินหรือเปิดบัญชีม้า",
    "online_gambling_scam": "พบสัญญาณพนันออนไลน์หลอกลวง",
    "phishing_otp_credentials": "พบสัญญาณหลอกขอ OTP หรือข้อมูลล็อกอิน",
    "pyramid_ponzi_mlm": "พบสัญญาณแชร์ลูกโซ่หรือ MLM หลอกลวง",
    "romance_scam": "พบสัญญาณหลอกรักออนไลน์",
    "sim_swap_account_takeover": "พบสัญญาณสวมซิมหรือยึดบัญชี",
    "task_job_scam": "พบสัญญาณหลอกงานออนไลน์รายได้ง่าย",
}

_level_clf = None
_type_clf = None


def _load_models():
    """Lazy-load joblib models on first call."""
    global _level_clf, _type_clf
    if _level_clf is not None:
        return _level_clf, _type_clf

    level_path = MODEL_DIR / "student_level.joblib"
    type_path = MODEL_DIR / "student_type.joblib"

    if not level_path.exists() or not type_path.exists():
        raise FileNotFoundError(
            f"ML models not found in {MODEL_DIR}. "
            "Run algorithm/02_train_student.py first."
        )

    _level_clf = load(level_path)
    _type_clf = load(type_path)
    logger.info("Loaded ML models from %s", MODEL_DIR)
    return _level_clf, _type_clf


def assess_feed_risk(text: str) -> dict:
    """
    Assess risk level of feed caption text using trained ML models.

    Pipeline: text → TF-IDF (inside pipeline) → LogisticRegression → risk_level + scam_type.

    Args:
        text: Caption text to assess.

    Returns:
        Dict with risk_level, risk_reasons, scam_types, and confidence scores.
    """
    level_clf, type_clf = _load_models()

    proba_l = level_clf.predict_proba([text])[0]
    classes_l = level_clf.named_steps["clf"].classes_
    pred_level = int(classes_l[np.argmax(proba_l)])
    conf_l = float(np.max(proba_l))
    expected_risk = float(np.dot(proba_l, classes_l))

    proba_t = type_clf.predict_proba([text])[0]
    classes_t = type_clf.named_steps["clf"].classes_
    pred_type = str(classes_t[np.argmax(proba_t)])
    conf_t = float(np.max(proba_t))

    risk_reasons: list[str] = []
    primary_reason = SCAM_TYPE_REASONS.get(pred_type, f"ตรวจพบสัญญาณ: {pred_type}")
    risk_reasons.append(primary_reason)

    top_indices = np.argsort(proba_t)[::-1]
    for idx in top_indices[1:3]:
        if proba_t[idx] >= 0.15 and str(classes_t[idx]) != "benign_or_unknown":
            reason = SCAM_TYPE_REASONS.get(
                str(classes_t[idx]), f"ตรวจพบสัญญาณ: {classes_t[idx]}"
            )
            risk_reasons.append(reason)

    return {
        "risk_level": pred_level,
        "risk_score": round(expected_risk, 3),
        "risk_reasons": risk_reasons,
        "scam_types": [pred_type],
        "confidence_level": round(conf_l, 3),
        "confidence_type": round(conf_t, 3),
    }
