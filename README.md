# Seeker — Scam Detection for Thai Social Media

ระบบตรวจจับโฆษณาและโพสต์หลอกลวงบน Meta (Facebook/Instagram) โดยใช้ ML pipeline ที่ประเมินระดับความเสี่ยง (1–5) และจำแนกประเภทการหลอกลวง เช่น phishing, investment scam, romance scam เป็นต้น

ระบบทำงานแบบ near real-time ผ่าน Celery periodic tasks ที่ poll ข้อมูลจาก Supabase ทุก 60 วินาที ประเมินความเสี่ยง แล้วเขียนผลลัพธ์กลับเข้า database

## Architecture Overview

```
┌────────────┐      ┌───────────┐      ┌──────────────────┐
│  FastAPI    │◄────►│   Redis   │◄────►│  Celery Workers  │
│  (API)      │      │  (Broker) │      │  - algorithm_ad  │
└─────┬──────┘      └───────────┘      │  - algorithm_feed│
      │                                 └────────┬─────────┘
      │                                          │
      ▼                                          ▼
┌────────────┐                          ┌──────────────────┐
│ Prometheus │                          │    Supabase      │
│ + Grafana  │                          │  (PostgreSQL)    │
└────────────┘                          └──────────────────┘
```

### How It Works

1. **Celery Beat** ส่ง task `process_pending_ads` และ `process_pending_feeds` ทุก 60 วินาที
2. **Workers** ดึงข้อมูลที่ยังไม่ได้ประเมิน (`ad_risk_level IS NULL`) จาก Supabase (batch ละ 50 records)
3. ทำความสะอาดข้อความ → extract URLs → tokenize ด้วย pythainlp
4. ส่งเข้า ML model (TF-IDF + LogisticRegression) เพื่อทำนาย **risk_level** (1–5) และ **scam_type**
5. เขียนผลลัพธ์กลับเข้า Supabase พร้อม risk_reasons เป็นภาษาไทย

## Tech Stack

| Category | Stack |
|---|---|
| API | FastAPI, Uvicorn |
| Task Queue | Celery, Redis, Celery Beat |
| Database | Supabase (PostgreSQL) |
| ML | scikit-learn, pythainlp, joblib, pandas, numpy |
| LLM (labeling) | Ollama |
| Monitoring | Prometheus, Grafana, Flower |
| Experiment Tracking | MLflow |
| Build | uv, hatch |

## Project Structure

```
├── main.py                  # FastAPI entry point
├── pyproject.toml           # Dependencies & build config
│
├── core/
│   ├── app.py               # FastAPI app factory (CORS, middleware, routers)
│   ├── config.py            # Pydantic settings — loads from .env
│   ├── celery.py            # Celery app + Beat schedule (60s intervals)
│   └── mlflow.py            # MLflow experiment tracking helpers
│
├── api/v1/routers/
│   ├── health.py            # GET /api/v1/health
│   └── monitoring.py        # detailed, readiness, liveness probes
│
├── services/
│   ├── algorithm_ad/        # Meta Ad risk assessment
│   │   ├── algorithm.py     # ML inference (assess_ad_risk)
│   │   ├── repository.py    # Supabase CRUD for meta_ad_response
│   │   └── tasks.py         # Celery task — process_pending_ads
│   └── algorithm_feed/      # Meta Feed risk assessment (same pattern)
│       ├── algorithm.py
│       ├── repository.py
│       └── tasks.py
│
├── shared/
│   ├── model.py             # Thai tokenizer, scam taxonomy, Ollama client, JSONL I/O
│   ├── constants.py         # DB table names (seeker schema)
│   ├── database.py          # Supabase client singleton
│   ├── logging_config.py    # Structured JSON logging
│   ├── metrics.py           # Prometheus middleware
│   └── utils.py             # Caption cleaning, URL extraction, Thai date parsing
│
├── algorithm/               # Offline ML pipeline (run manually)
│   ├── 01_label_with_ollama.py   # Teacher: label data via LLM
│   ├── 02_train_student.py       # Student: train TF-IDF + LogReg
│   ├── 03_infer.py               # Batch inference
│   └── predict_for_web.py        # Generate dashboard JSON
│
├── models/                  # Trained models (.joblib)
│   ├── student_level.joblib      # Risk level classifier (1–5)
│   └── student_type.joblib       # Scam type classifier
│
├── data/                    # Training data (JSONL format)
├── schemas/                 # Pydantic request/response schemas
├── templates/               # Static prediction dashboard (HTML/CSS/JS)
├── migrations/              # SQL migration scripts (v1, v2)
│
└── deployments/
    ├── docker-compose.yml   # Full stack (8 services)
    ├── prometheus.yml       # Prometheus scrape config
    └── docker/
        ├── Dockerfile.api
        ├── Dockerfile.algorithm_ad
        ├── Dockerfile.algorithm_feed
        └── Dockerfile.beat
```

## ML Pipeline — Teacher-Student Approach

ใช้ 2-stage approach ในการสร้าง model:

### Stage 1: Teacher Labeling (Ollama)

ใช้ LLM (ผ่าน Ollama) เป็น teacher สำหรับ label ข้อมูล โดยมี system prompt ที่กำหนดเกณฑ์การให้คะแนน:

| Risk Level | ความหมาย |
|---|---|
| 1 | ปลอดภัย — สนทนาปกติ ข่าว โฆษณาทั่วไป |
| 2 | ต่ำ — น่าสงสัยเล็กน้อย โปรโมชั่นเกินจริง แต่ไม่ขอเงิน/ข้อมูล |
| 3 | ปานกลาง — มีสัญญาณหลอกลวงบางส่วน สร้างความเร่งด่วน |
| 4 | สูง — ขอเงิน/ข้อมูลส่วนตัว/OTP โดยตรง แอบอ้างหน่วยงาน |
| 5 | สูงมาก — หลายสัญญาณรุนแรงพร้อมกัน (ข่มขู่ + ขอเงิน + แอบอ้าง) |

### Stage 2: Student Training (scikit-learn)

Train lightweight model จาก labeled data:
- **Feature extraction:** TF-IDF with `pythainlp` Thai tokenizer (newmm engine)
- **Classifier:** LogisticRegression (inside sklearn Pipeline)
- **Output models:** `student_level.joblib` (risk 1–5), `student_type.joblib` (scam category)

### Scam Categories

ระบบรองรับ 18 ประเภทการหลอกลวง:

| กลุ่ม | ประเภท |
|---|---|
| ขโมยบัญชี | `phishing_otp_credentials`, `sim_swap_account_takeover` |
| แอบอ้าง | `impersonation_agency_bank`, `call_center_scam`, `fake_government_notification` |
| หลอกจ่ายเงิน | `delivery_fee_customs`, `advance_fee_refund`, `loan_fee_scam` |
| ลงทุน | `investment_high_return`, `crypto_forex_scam`, `pyramid_ponzi_mlm` |
| งาน | `task_job_scam` |
| หลอกอารมณ์ | `romance_scam`, `lottery_prize_scam`, `fake_charity_donation` |
| เทคนิค | `malware_install`, `fake_shopping_marketplace`, `money_mule_recruitment` |
| พนัน | `online_gambling_scam` |
| ปกติ | `benign_or_unknown` |

### Run ML Pipeline

```bash
# 1. Label ข้อมูลด้วย Ollama (ต้องรัน Ollama server ก่อน)
python algorithm/01_label_with_ollama.py

# 2. Train student models จาก labeled data
python algorithm/02_train_student.py

# 3. Run batch inference
python algorithm/03_infer.py

# 4. (Optional) สร้าง JSON สำหรับ dashboard
python algorithm/predict_for_web.py
```

Output จะถูกบันทึกใน `models/` และ `data/`

## Getting Started

### Prerequisites

- Python 3.11+
- Redis server
- Supabase project (พร้อม schema `seeker`)
- [uv](https://docs.astral.sh/uv/) package manager

### Setup

```bash
# 1. Clone repository
git clone <repo-url>
cd MLOPS

# 2. Install dependencies
uv sync

# 3. Configure environment
cp .env.example .env
```

แก้ไข `.env` ใส่ค่าให้ครบ:

```env
MODE=development
DEBUG=true
REDIS_HOST=localhost
REDIS_PORT=6379
REDIS_DB=0
REDIS_PASSWORD=
SUPABASE_URL=https://xxx.supabase.co
SUPABASE_KEY=your-anon-key
SUPABASE_USER=
SUPABASE_PASSWORD=
SUPABASE_SCHEMA=seeker
LOG_LEVEL=info
SUPPRESS_HTTPX=true
```

### Database Setup

รัน migration scripts ใน `migrations/` กับ Supabase:

- `migrations/v1/` — สร้างตาราง `request`, `meta_ad_response`, `meta_feed_response`, `meta_status_response`
- `migrations/v2/` — เพิ่มตาราง `meta_report_response`

### Run Locally

ต้องเปิด 4 terminal:

```bash
# Terminal 1 — API server
python main.py

# Terminal 2 — Ad worker
celery -A core.celery worker -Q algorithm_ad -l info

# Terminal 3 — Feed worker
celery -A core.celery worker -Q algorithm_feed -l info

# Terminal 4 — Periodic task scheduler
celery -A core.celery beat -l info
```

API จะพร้อมใช้งานที่ `http://localhost:8000`

### Run with Docker Compose

```bash
cd deployments
docker-compose up -d
```

Docker Compose จะ start ทุก service พร้อมกัน รวมถึง monitoring stack:

| Service | Container Name | Port | Description |
|---|---|---|---|
| API | seeker-api | 8000 | FastAPI server |
| Redis | seeker-redis | 6379 | Message broker & result backend |
| Algorithm AD | seeker-algorithm-ad | — | Celery worker สำหรับ Meta Ads |
| Algorithm Feed | seeker-algorithm-feed | — | Celery worker สำหรับ Meta Feeds |
| Beat | seeker-beat | — | Celery Beat scheduler |
| Prometheus | seeker-prometheus | 9090 | Metrics collection |
| Grafana | seeker-grafana | 3000 | Metrics dashboard (admin/admin) |
| Flower | seeker-flower | 5555 | Celery monitoring UI |

## API Endpoints

| Method | Path | Description |
|---|---|---|
| GET | `/` | API info |
| GET | `/docs` | Swagger UI (interactive API docs) |
| GET | `/api/v1/health` | Health check |
| GET | `/api/v1/monitoring/detailed` | สถานะ API, Database, Broker, Workers |
| GET | `/api/v1/monitoring/readiness` | Readiness probe (สำหรับ K8s) |
| GET | `/api/v1/monitoring/liveness` | Liveness probe (สำหรับ K8s) |
| GET | `/metrics` | Prometheus metrics |

## Monitoring

- **Prometheus** — scrape metrics จาก FastAPI (`/metrics`) ทุก 15 วินาที, เก็บข้อมูล 15 วัน
- **Grafana** — visualize metrics, เข้าถึงที่ `http://localhost:3000` (default: admin/admin)
- **Flower** — monitor Celery workers/tasks ที่ `http://localhost:5555`

## Prediction Dashboard

Static dashboard อยู่ใน `templates/` สำหรับดูผลการทำนาย:

- `index.html` — หน้าหลักแสดงผลการ predict
- `predictions.json` — ข้อมูล prediction ทั้งหมด
- `summary.json` — สรุปสถิติ (จำนวนตาม risk level, scam type)

สร้างข้อมูลสำหรับ dashboard ด้วย `python algorithm/predict_for_web.py`
