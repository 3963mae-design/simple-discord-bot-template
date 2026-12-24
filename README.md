# Simple Discord Bot Template (Python / discord.py)

เทมเพลตบอทจัดการเซิร์ฟเวอร์ Discord แบบเรียบง่าย เบาเครื่อง และพร้อมใช้งานทันที ใช้แค่ `discord.py` + `SQLite` (WAL mode) ไม่มีไลบรารีหนัก เหมาะสำหรับโคลนไปปรับแต่งใช้งานในเซิร์ฟเวอร์ตัวเองหรือต่อยอดต่อได้ง่าย

## ฟีเจอร์หลัก (3 ระบบ)

1. **ประกาศ (Announce):** ส่งประกาศแบบ Embed พร้อมหน้าพรีวิวก่อนส่งจริง, ปุ่มนับยอดรับทราบ, ส่งผ่าน Webhook Persona (`Server Notice`) หรือบอทปกติ, คำสั่ง `/say`, และตั้งเวลาประกาศล่วงหน้า (เก็บใน SQLite รีสตาร์ทไม่หาย)
2. **ทิกเก็ต (Ticket):** กดปุ่มเปิดห้องคุยส่วนตัวกับแอดมิน และกดปิดห้องพร้อมสรุปข้อความล่าสุดส่งเข้าห้อง Log อัตโนมัติ (ปุ่มกดใช้งานต่อได้แม้รีสตาร์ทบอท)
3. **จัดกิจกรรม / แจกของรางวัล (Giveaway):** สร้างกิจกรรมกำหนดของรางวัล ระยะเวลา และจำนวนผู้โชคดี สมาชิกกดปุ่มลงชื่อเข้าร่วมได้ทันที และระบบจะสุ่มผู้โชคดีพร้อมประกาศผลให้อัตโนมัติเมื่อครบเวลา

---

## โครงสร้างไฟล์

```text
github-template/
├── main.py                  # จุดเริ่มต้นของบอท โหลด Cogs และ Persistent Views
├── config.py                # โหลดค่าจาก .env / Environment Variables
├── requirements.txt         # แพ็กเกจที่ต้องใช้ (discord.py, tzdata)
├── .env.example             # ตัวอย่างไฟล์ตั้งค่าความลับ
├── core/
│   ├── checks.py            # ตรวจสิทธิ์เจ้าของบอท / แอดมิน
│   ├── data_loader.py       # โหลดและรีโหลดไฟล์ JSON ใน data/
│   ├── db.py                # จัดการฐานข้อมูล SQLite (bot_data.db)
│   ├── logger.py            # จัดรูปแบบ Console Log
│   ├── theme.py             # คุมโทนสี Embed / เส้นคั่น / Footer
│   └── webhook_sender.py    # ส่งประกาศผ่าน Webhook พร้อม fallback
├── cogs/
│   ├── admin.py             # คำสั่งระบบ (!ping, !status, !sync, !reload_data)
│   ├── announce.py          # ระบบประกาศและตั้งเวลาประกาศ
│   ├── ticket.py            # ระบบ Ticket เปิด-ปิดห้องส่วนตัว
│   └── giveaway.py          # ระบบจัดกิจกรรมและสุ่มผู้โชคดี
└── data/
    ├── theme_config.json    # ตั้งค่าสีธีม เส้นคั่น และ Footer
    ├── messages_config.json # แก้ไขข้อความ Embed และชื่อปุ่มทั้งหมดจากที่เดียว
    └── server_ids.json      # เก็บ ID ห้อง / ยศ / หมวดหมู่ของเซิร์ฟเวอร์
```

---

## Quick Start (เริ่มใช้งานใน 2 นาที)

### 1. เตรียมบอทบน Discord Developer Portal
1. สร้างแอปและบอทที่ [Discord Developer Portal](https://discord.com/developers/applications)
2. ไปที่เมนู **Bot** แล้วเปิด Privileged Gateway Intents 2 ตัว:
   - **SERVER MEMBERS INTENT**
   - **MESSAGE CONTENT INTENT**
3. เชิญบอทเข้าเซิร์ฟเวอร์ด้วยสิทธิ์พื้นฐานที่จำเป็น (`Send Messages`, `Embed Links`, `Attach Files`, `Manage Channels`, `Manage Webhooks`, `Read Message History`)

### 2. ติดตั้งและตั้งค่า `.env`
```bash
pip install -r requirements.txt
cp .env.example .env
```
เปิดไฟล์ `.env` แล้วใส่ค่าจริง:
```env
DISCORD_TOKEN=your_bot_token_here
GUILD_ID=0
OWNER_ID=0
COMMAND_PREFIX=!
LOG_LEVEL=INFO
```
> หมายเหตุ: หากไม่ตั้ง `GUILD_ID` สามารถเปิดบอทแล้วพิมพ์ `!sync` ในเซิร์ฟเวอร์เพื่อให้ Slash Command ขึ้นทันทีได้เช่นกัน

### 3. รันบอท
```bash
python main.py
```
ไฟล์ฐานข้อมูล `bot_data.db` จะถูกสร้างขึ้นอัตโนมัติในครั้งแรกที่รัน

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
| `/schedule_announce` | แอดมิน / เจ้าของ | ตั้งเวลาส่งประกาศล่วงหน้า (เวลาไทย `YYYY-MM-DD HH:MM`) |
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

## วิธีปรับแต่งข้อความ ธีม และ ID ห้อง (`data/`)

แก้ไขไฟล์ JSON ในโฟลเดอร์ `data/` แล้วพิมพ์ `!reload_data` (หรือ `/bot_reload_data`) ใน Discord เพื่ออัปเดตทันทีโดยไม่ต้องรีสตาร์ทบอท:

- **`data/theme_config.json`** — เปลี่ยนสี Embed (`primary_hex`, `accent_hex`, `alert_hex`), เส้นคั่น (`divider`), ข้อความท้าย Embed (`footer_text`) และรูปมุมขวา (`thumbnail_url`)
- **`data/messages_config.json`** — แก้ข้อความปุ่ม, หัวข้อ/คำอธิบาย Ticket, ชื่อ Webhook ประกาศ (`Server Notice`) และข้อความประกาศผลกิจกรรมได้จากที่เดียว
- **`data/server_ids.json`** — ใส่ ID ห้องเริ่มต้น (`announcements`, `ticket`, `giveaway`, `admin_log`), หมวดหมู่ (`categories.ticket`) และยศแจ้งเตือน (`roles.notify_announce`, `roles.notify_event`)

---

## ตัวอย่างหน้าตาบอท (Screenshots)

> ⚠️ **คำเตือนก่อนอัปโหลดรูปตัวอย่างขึ้น GitHub:** กรุณาเบลอหรือปิดบังชื่อเซิร์ฟเวอร์จริง, ชื่อสมาชิก, User ID, Channel ID และข้อมูลส่วนตัวทุกอย่างก่อนอัปโหลดภาพ

- `<!-- แปะรูปตัวอย่างหน้าพรีวิว /announce หรือประกาศที่ส่งแล้ว -->`
- `<!-- แปะรูปตัวอย่างปุ่มเปิด/ปิด Ticket และห้อง Log -->`
- `<!-- แปะรูปตัวอย่างการ์ดกิจกรรม /giveaway_create และประกาศผลผู้โชคดี -->`

---

## License

เผยแพร่ภายใต้สัญญาอนุญาต [MIT License](LICENSE)
