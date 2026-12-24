# Simple Discord Bot Template (Python / discord.py)

![CI](https://github.com/3963mae-design/simple-discord-bot-template/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![discord.py](https://img.shields.io/badge/discord.py-2.3+-5865F2?logo=discord&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-WAL%20Mode-003B57?logo=sqlite&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Ready-2496ED?logo=docker&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

เทมเพลตบอทจัดการเซิร์ฟเวอร์ Discord แบบเรียบง่าย เบาเครื่อง และพร้อมใช้งานจริง ใช้แค่ `discord.py` + `SQLite` (WAL mode + thread-safe `RLock` + atomic transitions) แก้ไขข้อความ/ธีม/ID ห้องได้ทันทีจาก `data/*.json` รองรับทั้งการรันด้วย Python ปกติและ Docker พร้อม Unit Tests (`pytest`) และ GitHub Actions CI

> **English Summary:** Lightweight, production-ready Discord server management bot template built with **Python 3.12**, **discord.py**, and **SQLite (WAL mode)**. Includes Announcements & Scheduling (with Webhook personas), private Tickets with transcript logs, automated Giveaways, customizable JSON themes/messages, Docker support, offline `pytest` unit tests, and GitHub Actions CI.

---

## ฟีเจอร์หลัก (3 ระบบ)

1. **ประกาศ (Announce):** ส่งประกาศแบบ Embed พร้อมหน้าพรีวิวก่อนส่งจริง, ปุ่มนับยอดรับทราบ (Persistent View), ส่งผ่าน Webhook Persona (`Server Notice`) หรือบอทปกติ, คำสั่ง `/say`, และตั้งเวลาประกาศล่วงหน้าลง SQLite (เก็บแบบ UTC และแสดงผลตาม `BOT_TIMEZONE`)
2. **ทิกเก็ต (Ticket):** กดปุ่มเปิดห้องคุยส่วนตัวกับแอดมิน (เห็นเฉพาะผู้เปิด แอดมิน และบอท) และกดปิดห้องพร้อมสรุปข้อความล่าสุดส่งเข้าห้อง `admin_log` อัตโนมัติ (ป้องกันการกดปิดซ้ำด้วย atomic SQL update)
3. **จัดกิจกรรม / แจกของรางวัล (Giveaway):** สร้างกิจกรรมกำหนดของรางวัล ระยะเวลา และจำนวนผู้โชคดี สมาชิกกดปุ่มลงชื่อเข้าร่วมได้ทันที และระบบจะสุ่มผู้โชคดีไม่ซ้ำรายชื่อพร้อมประกาศผลให้อัตโนมัติเมื่อครบเวลา (รีสตาร์ทบอทก็ยังกดได้)

---

## แผนภาพการทำงาน (Architecture & Workflow)

```mermaid
flowchart LR
    U[Discord Users / Admins] -->|Slash & Prefix Commands / Buttons| B[ServerBot - main.py]
    B --> C1[AdminCog]
    B --> C2[AnnounceCog + Scheduler Loop]
    B --> C3[TicketCog]
    B --> C4[GiveawayCog + Giveaway Loop]

    C1 & C2 & C3 & C4 --> DL[DataLoader - data/*.json]
    C1 & C2 & C3 & C4 --> TH[ThemeManager]
    C2 --> WH[WebhookSender + Fallback]
    C2 & C3 & C4 --> DB[(SQLite WAL + RLock)]
    B --> LOG[Logger - Console / Rotating File]
```

---

## โครงสร้างไฟล์

```text
simple-discord-bot-template/
├── main.py                  # จุดเริ่มต้นของบอท โหลด Cogs, Persistent Views และ Error Handler
├── config.py                # โหลดค่าจาก .env / Environment Variables (stdlib dotenv)
├── requirements.txt         # แพ็กเกจหลัก (discord.py, tzdata)
├── pyproject.toml           # ตั้งค่า pytest และ ruff
├── .env.example             # ตัวอย่างไฟล์ตั้งค่าตัวแปรแวดล้อม (ไม่มีค่าลับ)
├── Dockerfile               # คอนเทนเนอร์น้ำหนักเบา (non-root user)
├── docker-compose.yml       # รันบอทด้วยคำสั่งเดียวพร้อม persistent volumes
├── .github/workflows/ci.yml # GitHub Actions: syntax check, ruff lint และ pytest
├── core/
│   ├── checks.py            # ตรวจสิทธิ์เจ้าของบอท / แอดมิน
│   ├── data_loader.py       # โหลดและรีโหลดไฟล์ JSON ใน data/ อย่างปลอดภัย
│   ├── db.py                # SQLite helper (WAL, RLock, parameterized SQL, atomic update)
│   ├── logger.py            # จัดรูปแบบ Console Log และ RotatingFileHandler (ทางเลือก)
│   ├── theme.py             # คุมโทนสี Embed / เส้นคั่น / Footer
│   └── webhook_sender.py    # ส่งประกาศผ่าน Webhook พร้อม fallback เป็นบอทปกติ
├── cogs/
│   ├── admin.py             # คำสั่งระบบ (!ping, !status, !sync, !reload_data)
│   ├── announce.py          # ระบบประกาศและตั้งเวลาประกาศ
│   ├── ticket.py            # ระบบ Ticket เปิด-ปิดห้องส่วนตัวพร้อม Log
│   └── giveaway.py          # ระบบจัดกิจกรรมและสุ่มผู้โชคดี
├── data/
│   ├── theme_config.json    # ตั้งค่าสีธีม เส้นคั่น และ Footer
│   ├── messages_config.json # แก้ไขข้อความ Embed และชื่อปุ่มทั้งหมดจากที่เดียว
│   └── server_ids.json      # เก็บ ID ห้อง / ยศ / หมวดหมู่ของเซิร์ฟเวอร์
└── tests/
    ├── test_db.py           # ทดสอบ SQLite, atomic transition, timezone และกัน SQL injection
    ├── test_config_and_data.py # ทดสอบ config, logger และ DataLoader fallback
    └── test_bot_logic.py    # ทดสอบสุ่ม Giveaway, parse เวลาประกาศ, URL validator และ Ticket
```

---

## ตารางตัวแปร `.env`

| ตัวแปร | จำเป็น | ค่าเริ่มต้น | คำอธิบาย |
| --- | :---: | --- | --- |
| `DISCORD_TOKEN` | ✅ | - | โทเค็นบอทจาก Discord Developer Portal (**ห้าม commit ขึ้น GitHub**) |
| `GUILD_ID` | แนะนำ | `0` | ID เซิร์ฟเวอร์เพื่อให้ Slash Commands ซิงก์ทันทีตอนเปิดบอท |
| `OWNER_ID` | แนะนำ | `0` | ID เจ้าของบอท (ถ้าไม่ใส่จะใช้เจ้าของแอป Discord แทน) |
| `COMMAND_PREFIX` | ไม่จำเป็น | `!` | คำนำหน้าคำสั่ง Prefix เช่น `!ping`, `!status` |
| `BOT_TIMEZONE` | ไม่จำเป็น | `Asia/Bangkok` | โซนเวลาสำหรับตั้งเวลาประกาศและ Ticket Log |
| `DB_PATH` | ไม่จำเป็น | `bot_data.db` | พาธไฟล์ฐานข้อมูล SQLite |
| `LOG_LEVEL` | ไม่จำเป็น | `INFO` | ระดับ Log (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `LOG_FILE` | ไม่จำเป็น | *(ว่าง)* | ระบุพาธไฟล์ Log แบบหมุนเวียน เช่น `logs/bot.log` (ปล่อยว่างเพื่อแสดงเฉพาะ Console) |

---

## วิธีติดตั้งและรันใช้งาน

### ขั้นเตรียมบอทบน Discord Developer Portal
1. สร้างแอปและบอทที่ [Discord Developer Portal](https://discord.com/developers/applications)
2. ไปที่เมนู **Bot** แล้วเปิด Privileged Gateway Intents 2 ตัว:
   - **SERVER MEMBERS INTENT**
   - **MESSAGE CONTENT INTENT**
3. เชิญบอทเข้าเซิร์ฟเวอร์ด้วยสิทธิ์ที่จำเป็น (`Send Messages`, `Embed Links`, `Attach Files`, `Manage Channels`, `Manage Webhooks`, `Read Message History`)

### วิธีที่ 1: รันด้วย Python ปกติ
```bash
git clone https://github.com/3963mae-design/simple-discord-bot-template.git
cd simple-discord-bot-template

python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# แก้ไขไฟล์ .env แล้วใส่ DISCORD_TOKEN, GUILD_ID, OWNER_ID
python main.py
```
> หมายเหตุ: หากไม่ตั้ง `GUILD_ID` สามารถเปิดบอทแล้วพิมพ์ `!sync` ในเซิร์ฟเวอร์เพื่อให้ Slash Command ขึ้นทันทีได้

### วิธีที่ 2: รันด้วย Docker Compose
```bash
cp .env.example .env
# แก้ไขไฟล์ .env แล้วใส่ค่าจริง
docker compose up -d --build
```
ดู Log ของบอท:
```bash
docker compose logs -f
```
ข้อมูลฐานข้อมูลจะถูกเก็บแยกไว้ใน `./storage/bot_data.db` และ Log ใน `./logs/` อัตโนมัติ

---

## การทดสอบและตรวจสอบโค้ด (Tests & Lint)

```bash
pip install -r requirements.txt pytest ruff

# เช็ก Syntax
python -m compileall -q main.py config.py core cogs tests

# เช็ก Lint
ruff check .

# รัน Unit Tests (ไม่ต้องต่อเน็ตกับ Discord)
pytest -v
```

---

## คำสั่งทั้งหมด

### คำสั่งระบบ (Admin / Owner)
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `!ping` | ทุกคน | เช็กค่าความหน่วง (Latency) ของบอท |
| `!status` / `/bot_status` | เจ้าของบอท | ดูสถานะบอท, Uptime, RAM, Cogs ที่โหลด และจุดที่ต้องเช็ก |
| `!sync [guild\|global\|clear]` / `/bot_sync` | เจ้าของบอท | ซิงก์ Slash Commands เข้าเซิร์ฟเวอร์ |
| `!reload_data` / `/bot_reload_data` | เจ้าของบอท | รีโหลดไฟล์ JSON ใน `data/` ทันทีโดยไม่ต้องรีสตาร์ทบอท |

### ระบบประกาศ (Announce)
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `/announce` | แอดมิน / เจ้าของ | สร้างประกาศแบบ Embed พร้อมหน้าพรีวิวก่อนส่งจริง และปุ่มนับยอด |
| `/say` | แอดมิน / เจ้าของ | ส่งข้อความธรรมดาหรือ Reply ข้อความในห้องแทนแอดมิน |
| `/schedule_announce` | แอดมิน / เจ้าของ | ตั้งเวลาส่งประกาศล่วงหน้า (`YYYY-MM-DD HH:MM`) |
| `/schedule_list` | แอดมิน / เจ้าของ | ดูรายการประกาศที่รอส่ง |
| `/schedule_cancel` | แอดมิน / เจ้าของ | ยกเลิกประกาศที่ตั้งเวลาไว้ตามเลขคิว |

### ระบบทิกเก็ต (Ticket)
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `/ticket_panel` | แอดมิน / เจ้าของ | ส่งหรืออัปเดตปุ่มเปิด Ticket ในห้องที่เลือก |

### ระบบกิจกรรม / แจกของรางวัล (Giveaway)
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `/giveaway_create` | แอดมิน / เจ้าของ | สร้างกิจกรรมแจกของรางวัล พร้อมปุ่มลงชื่อและนับถอยหลัง |
| `/giveaway_end` | แอดมิน / เจ้าของ | ปิดกิจกรรมและสุ่มผู้โชคดีทันที |
| `/giveaway_reroll` | แอดมิน / เจ้าของ | สุ่มผู้โชคดีใหม่จากกิจกรรมที่จบไปแล้ว |
| `/giveaway_list` | แอดมิน / เจ้าของ | ดูรายการกิจกรรมที่กำลังเปิดรับลงชื่ออยู่ |

---

## License

เผยแพร่ภายใต้สัญญาอนุญาต [MIT License](LICENSE)
