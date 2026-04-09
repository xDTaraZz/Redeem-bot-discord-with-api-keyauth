# Bot Redeem Key

Discord Redeem Bot
เชื่อม KeyAuth (Seller Plan) + เซฟลงdatabase

## Features

- Redeem key ผ่าน Discord
- รองรับหลายแอปผ่าน `config.json`
- ผูก role อัตโนมัติตามแอป/สิทธิ์
- บันทึก key ที่ถูกใช้แล้วกันซ้ำในฐานข้อมูล
- รองรับ KeyAuth แผน Seller

## Quick Start

```bash
pip install -r requirements.txt
```

1. ตั้งค่า `.env` ให้ครบ (Token, Guild/Role/Channel, DB)
2. ตั้งค่าแอปใน `config.json` ตรง `sellerkey_apps`
3. รัน `database.sql` เพื่อสร้างฐานข้อมูล
4. run bot

```bash
python bot.py
```

## Stack

- Python
- discord.py
- MariaDB (aiomysql)
- KeyAuth Seller API