# Personal VPN · Peregrine 1.0.2

ชุดเดียวสำหรับ Windows, Android และเซิร์ฟเวอร์ Linux ใช้เลขรุ่นจาก `VERSION` และ `client/VERSION` ที่ตรงกัน ตรวจสถานะการทดสอบตาม SHA ใน [Phase Ledger](docs/reforge/PHASE_LEDGER.md) ก่อนเลือกแพ็กเกจ การผ่าน CI และการเผยแพร่เป็นคนละขั้นตอน

## เลือกคู่มือ

- ผู้ดูแลเซิร์ฟเวอร์ใหม่เริ่มจาก [DEPLOY](DEPLOY.md) ถ้าอัปเกรดจาก 0.1.1 ให้ใช้ [คู่มือย้ายระบบและย้อนกลับ](docs/reforge/SERVER_UPGRADE_v1.md) เพื่อรักษาคีย์และรายชื่ออุปกรณ์ที่ถูกถอนสิทธิ์
- ติดตั้ง [Windows](client/windows/README.md) หรือ [Android](client/android/README.md) แล้วนำเข้าโปรไฟล์แยกต่อเครื่อง เก็บ `exports/`, `.state/` และ `runtime/` เป็นความลับ
- อ่าน [ลำดับกฎและ DNS](ROUTING.md) ก่อนใช้ TunnelOnly และดู [การกู้การเชื่อมต่อ](RECOVERY.md) เมื่ออุปกรณ์สลับเครือข่ายหรือขึ้น Degraded

แพ็กเกจสำหรับเซิร์ฟเวอร์รวม DEPLOY และคู่มือย้ายระบบ คู่มือแอปและผลการทดสอบอยู่ในซอร์สที่ SHA เดียวกัน

## การเชื่อมต่อ

1. ใช้ IP ของ VPS เป็น endpoint โดยตรง รุ่น 1.x ไม่ค้น IP จากชื่อหรือ DDNS ตั้งชื่อ TLS/SNI แยกจาก IP ได้
2. เลือก REALITY ผ่าน TCP 443 หรือ Hysteria 2 ผ่าน UDP 443 ตามที่เซิร์ฟเวอร์เปิดไว้บนโปรไฟล์นั้น ทั้งคู่ใช้ IP เดียวกันได้ ถ้าเครือข่ายบล็อก IP ทั้งสองแบบอาจได้รับผลกระทบ
3. กด Connect แล้วดูผลตรวจ HTTPS ใน Inspector ตัวเลขเวลาไปถึงเซิร์ฟเวอร์อย่างเดียวไม่ยืนยันว่าใช้อินเทอร์เน็ตผ่าน VPN ได้
4. เมื่อยกเลิกการเชื่อมต่อกลางทาง ตรวจสถานะ Paused และขอบเขตการป้องกันก่อนเลือก Disconnect ซึ่งปล่อยการป้องกันของเซสชัน

## ตรวจงานพัฒนา

ตรวจสัญญาและเอกสารใน checkout ด้วย `python scripts/gen_spec.py --check` และ `python scripts/ci/validate.py docs`
งานทดสอบที่ต้องใช้ service, adapter, emulator และการสร้างแพ็กเกจอยู่ใน [Peregrine CI](.github/workflows/peregrine-ci.yml) ตรวจครบ 24 jobs บน SHA เดียวสำหรับแต่ละ Gate
