# Simple Discord Bot Template

![CI](https://github.com/3963mae-design/simple-discord-bot-template/actions/workflows/ci.yml/badge.svg)
![Python](https://img.shields.io/badge/Python-3.12+-3776AB?logo=python&logoColor=white)
![License](https://img.shields.io/badge/License-MIT-green)

เทมเพลตบอทจัดการเซิร์ฟเวอร์ Discord ใช้แค่ `discord.py` กับ `SQLite` (เปิด WAL mode) แก้ข้อความ สี Embed และ ID ห้องได้จากไฟล์ JSON ใน `data/` รันได้ทั้งแบบ Python ปกติและ Docker

## มีอะไรให้บ้าง

- **ประกาศ** — ส่งประกาศแบบ Embed พร้อมพรีวิวก่อนส่ง มีปุ่มนับยอดคนกดรับทราบ ส่งผ่าน Webhook หรือบอทปกติก็ได้ มีคำสั่ง `/say` และตั้งเวลาประกาศล่วงหน้าลง SQLite (เก็บเวลาเป็น UTC แสดงผลตาม `BOT_TIMEZONE`)
- **Ticket** — กดปุ่มเปิดห้องคุยส่วนตัวกับแอดมิน (เห็นเฉพาะคนเปิด แอดมิน และบอท) พอกดปิดห้องจะสรุปข้อความล่าสุดส่งเข้าห้อง `admin_log` ให้อัตโนมัติ
- **Giveaway** — ตั้งของรางวัล เวลา และจำนวนผู้โชคดี ให้สมาชิกกดปุ่มลงชื่อ ครบเวลาแล้วระบบสุ่มผู้โชคดีแบบไม่ซ้ำและประกาศผลให้เอง ปุ่มยังกดได้ต่อให้รีสตาร์ทบอทไปแล้ว

## โครงสร้างไฟล์

```text
simple-discord-bot-template/
├── main.py                  # entrypoint โหลด Cogs และ Persistent Views
├── config.py                # โหลดค่าจาก .env
├── requirements.txt         # discord.py, tzdata
├── pyproject.toml           # ตั้งค่า pytest กับ ruff
├── .env.example             # ตัวอย่างไฟล์ตั้งค่า
├── Dockerfile
├── docker-compose.yml
├── .github/workflows/ci.yml # เช็ก syntax, ruff และ pytest
├── core/
│   ├── checks.py            # เช็กสิทธิ์เจ้าของบอท / แอดมิน
│   ├── data_loader.py       # โหลดและรีโหลด JSON ใน data/
│   ├── db.py                # SQLite helper
│   ├── logger.py            # log ออก console หรือไฟล์ (ถ้าตั้งค่าไว้)
│   ├── theme.py             # สี Embed เส้นคั่น footer
│   └── webhook_sender.py    # ส่งผ่าน Webhook ถ้าไม่ได้ก็สลับไปใช้บอทส่งแทน
├── cogs/
│   ├── admin.py             # !ping, !status, !sync, !reload_data
│   ├── announce.py          # ระบบประกาศและตั้งเวลา
│   ├── ticket.py            # ระบบ Ticket
│   └── giveaway.py          # ระบบ Giveaway
├── data/
│   ├── theme_config.json    # สีธีม เส้นคั่น footer
│   ├── messages_config.json # ข้อความ Embed และชื่อปุ่ม
│   └── server_ids.json      # ID ห้อง / ยศ / หมวดหมู่
└── tests/
    ├── test_db.py
    ├── test_config_and_data.py
    └── test_bot_logic.py
```

## ตัวแปรใน `.env`

| ตัวแปร | จำเป็น | ค่าเริ่มต้น | คำอธิบาย |
| --- | :---: | --- | --- |
| `DISCORD_TOKEN` | ใช่ | - | โทเค็นบอทจาก Discord Developer Portal (ห้าม commit) |
| `GUILD_ID` | แนะนำ | `0` | ID เซิร์ฟเวอร์ ให้ Slash Commands ซิงก์ทันทีตอนเปิดบอท |
| `OWNER_ID` | แนะนำ | `0` | ID เจ้าของบอท (ถ้าไม่ใส่จะใช้เจ้าของแอปบน Discord แทน) |
| `COMMAND_PREFIX` | ไม่ | `!` | prefix คำสั่ง เช่น `!ping`, `!status` |
| `BOT_TIMEZONE` | ไม่ | `Asia/Bangkok` | โซนเวลาสำหรับตั้งเวลาประกาศและ Ticket Log |
| `DB_PATH` | ไม่ | `bot_data.db` | พาธไฟล์ SQLite |
| `LOG_LEVEL` | ไม่ | `INFO` | ระดับ log (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `LOG_FILE` | ไม่ | *(ว่าง)* | พาธไฟล์ log เช่น `logs/bot.log` (ปล่อยว่างจะออกแค่ console) |

## การติดตั้งและรัน

### เตรียมบอทบน Discord Developer Portal
1. สร้างแอปและบอทที่ [Discord Developer Portal](https://discord.com/developers/applications)
2. เข้าหน้า **Bot** แล้วเปิด **SERVER MEMBERS INTENT** กับ **MESSAGE CONTENT INTENT**
3. เชิญบอทเข้าเซิร์ฟเวอร์โดยให้สิทธิ์ `Send Messages`, `Embed Links`, `Attach Files`, `Manage Channels`, `Manage Webhooks`, `Read Message History`

### รันด้วย Python ปกติ
```bash
git clone https://github.com/3963mae-design/simple-discord-bot-template.git
cd simple-discord-bot-template

python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env
# ใส่ DISCORD_TOKEN, GUILD_ID, OWNER_ID ใน .env
python main.py
```
ถ้าไม่ได้ใส่ `GUILD_ID` เปิดบอทเสร็จแล้วพิมพ์ `!sync` ในเซิร์ฟเวอร์เพื่อให้ Slash Command ขึ้นทันทีก็ได้

### รันด้วย Docker
```bash
cp .env.example .env
# ใส่ค่าจริงใน .env
docker compose up -d --build
```
ดู log:
```bash
docker compose logs -f
```
ไฟล์ฐานข้อมูลจะอยู่ที่ `./storage/bot_data.db` ส่วน log อยู่ที่ `./logs/`

## ทดสอบและเช็กโค้ด

```bash
pip install -r requirements.txt pytest ruff

python -m compileall -q main.py config.py core cogs tests
ruff check .
pytest -v
```
ชุด test รันแบบออฟไลน์ได้ ไม่ต้องต่อ Discord

## คำสั่งทั้งหมด

### ระบบ
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `!ping` | ทุกคน | เช็ก latency ของบอท |
| `!status` / `/bot_status` | เจ้าของบอท | ดูสถานะ Uptime, RAM และ Cogs ที่โหลดอยู่ |
| `!sync [guild\|global\|clear]` / `/bot_sync` | เจ้าของบอท | ซิงก์ Slash Commands |
| `!reload_data` / `/bot_reload_data` | เจ้าของบอท | โหลดไฟล์ JSON ใน `data/` ใหม่โดยไม่ต้องรีสตาร์ท |

### ประกาศ
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `/announce` | แอดมิน / เจ้าของ | สร้างประกาศแบบ Embed พร้อมพรีวิวก่อนส่งและปุ่มนับยอด |
| `/say` | แอดมิน / เจ้าของ | ส่งข้อความธรรมดาหรือ reply ข้อความในห้อง |
| `/schedule_announce` | แอดมิน / เจ้าของ | ตั้งเวลาส่งประกาศล่วงหน้า (`YYYY-MM-DD HH:MM`) |
| `/schedule_list` | แอดมิน / เจ้าของ | ดูรายการประกาศที่รอส่ง |
| `/schedule_cancel` | แอดมิน / เจ้าของ | ยกเลิกประกาศที่ตั้งเวลาไว้ตามเลขคิว |

### Ticket
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `/ticket_panel` | แอดมิน / เจ้าของ | ส่งหรืออัปเดตปุ่มเปิด Ticket ในห้องที่เลือก |

### Giveaway
| คำสั่ง | สิทธิ์ | คำอธิบาย |
| --- | --- | --- |
| `/giveaway_create` | แอดมิน / เจ้าของ | สร้างกิจกรรมแจกของพร้อมปุ่มลงชื่อและนับถอยหลัง |
| `/giveaway_end` | แอดมิน / เจ้าของ | ปิดกิจกรรมและสุ่มผู้โชคดีทันที |
| `/giveaway_reroll` | แอดมิน / เจ้าของ | สุ่มผู้โชคดีใหม่จากกิจกรรมที่จบแล้ว |
| `/giveaway_list` | แอดมิน / เจ้าของ | ดูรายการกิจกรรมที่กำลังเปิดอยู่ |

## License

[MIT License](LICENSE)
