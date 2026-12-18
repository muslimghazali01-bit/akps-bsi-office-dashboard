# Dashboard Pejabat — UNIT KOMUNIKASI DAN KORPORAT AKPS BSI

Papan maklumat digital (*Office TV Dashboard*) yang dibina khas untuk **Raspberry Pi 3 + TV (Mod Kiosk)** dan dikawal secara langsung daripada **PC atau telefon** dalam rangkaian Wi-Fi/LAN pejabat yang sama.

Direka dengan **tema gelap elegan ala iPhone (iOS) / Google Pixel Dark Mode**, ultra-ringan untuk RAM 1GB Raspberry Pi 3, dan dikemas kini secara **real-time** melalui *Server-Sent Events (SSE)*.

---

## Ciri-Ciri Utama

- **Kalendar Bulanan Hybrid (Masihi + Kalendar Islam / Hijri):**
  - Paparan grid sebulan penuh ala Google Calendar bersama tarikh **Hijri** pada setiap petak tarikh dan tajuk bulan Hijri (cth: *Jamadilakhir – Rejab 1448H*).
  - **Mod Hybrid:** Tambah/edit tugasan terus daripada Panel Admin PC (`/admin`) **dan** selaras secara automatik dengan **Google Calendar** melalui pautan iCal (`.ics`).
  - Jalur **Agenda Hari Ini & Akan Datang** di bahagian bawah kalendar.
- **Waktu Solat Rasmi Malaysia (JAKIM):**
  - Tetapan asal zon **`JHR02`** *(Johor Bahru, Kota Tinggi, Mersing, Kulai — Bangunan Sultan Iskandar)*.
  - Menyokong semua zon JAKIM seluruh Malaysia dengan *cache* bulanan SQLite serta kiraan *offline* automatik jika tiada internet.
  - Paparan kiraan detik (*countdown*) waktu solat seterusnya.
- **Paparan Kehadiran & Pergerakan Staf:**
  - Status berkod warna: **Hadir**, **Cuti**, **CTR**, **MC**, **Tugas Luar**, **Kursus**, **Kebenaran Keluar Pejabat (KKP)**, **Time Off**, dan **Tidak Hadir** berserta catatan lokasi/tarikh cuti.
  - Kemas kini **1 klik** dari PC Admin, sokong julat tarikh cuti/MC dan *auto-reset* pagi.
- **Ruang Pengumuman (Notice Board):**
  - Paparan memo/makluman pejabat dengan tahap keutamaan (*Makluman*, *Penting*, *Segera*) serta pusingan automatik jika terdapat lebih daripada satu pengumuman aktif.
- **30 Stesen Radio Popular Malaysia (Audio Terus di TV):**
  - Termasuk **Era FM, Sinar FM, Hot FM, Suria FM, Best FM, Johor FM, Zayan FM, IKIM FM, Radio An-Nur (MAINJ), Gegar, Kool 101, Molek FM, Nasional FM, Radio Klasik, Bernama Radio, BFM 89.9, Hitz, Fly FM, Mix, Lite, Traxx, MY, Melody, 988, Eight FM, Ai FM, Raaga, Minnal FM** dll.
  - Menggunakan enjin **`mpv`** di belakang tabir pada Raspberry Pi 3 (sangat jimat CPU/RAM, bunyi keluar terus melalui kabel **HDMI TV** atau bicu 3.5mm) dan boleh dikawal (Play, Stop, Mute, Volume, tambah stesen custom) dari PC.
  - Opsyen **Senyap Radio Automatik Semasa Masuk Waktu Solat**.

---

## Pemasangan Pantas pada Raspberry Pi 3

Pastikan Raspberry Pi 3 menggunakan **Raspberry Pi OS (Desktop)** dan disambungkan ke TV melalui HDMI serta Wi-Fi/LAN pejabat.

1. Buka Terminal di Raspberry Pi 3 dan muat turun repositori ini:
   ```bash
   git clone https://github.com/muslimghazali01-bit/akps-bsi-office-dashboard.git
   cd akps-bsi-office-dashboard
   ```

2. Jalankan skrip pemasangan automatik:
   ```bash
   bash scripts/setup_pi.sh
   ```
   Skrip ini akan secara automatik:
   - Memasang `mpv`, `python3-venv`, `unclutter`, dan utiliti skrin.
   - Menetapkan zon masa Malaysia (`Asia/Kuala_Lumpur`).
   - Memasang servis `systemd` (`akps-dashboard.service`) supaya pelayan berjalan automatik setiap kali Pi 3 dihidupkan.
   - Menetapkan **Chromium Kiosk Mode** skrin penuh automatik di TV serta mematikan *screen blanking*.

3. **Tetapan Audio HDMI TV (jika perlu):**
   ```bash
   sudo raspi-config
   ```
   Pilih **System Options → Audio → HDMI**, kemudian mulakan semula Pi 3:
   ```bash
   sudo reboot
   ```

---

## Cara Guna dari PC atau Telefon

Pastikan PC/telefon berada dalam Wi-Fi atau rangkaian LAN yang sama dengan Raspberry Pi 3:

- **Paparan TV (Skrin Penuh):** `http://<IP-PI3>:8000/`
- **Panel Kawalan Admin (PC / Telefon):** `http://<IP-PI3>:8000/admin`

*(Anda boleh melihat alamat IP Pi 3 dengan perintah `hostname -I` di Pi 3, atau rujuk tab **Tetapan** dalam Panel Admin.)*

---

## Cara Sambung Google Calendar (Mod Hybrid)

1. Buka [Google Calendar](https://calendar.google.com) di browser PC.
2. Pada senarai kalendar di sebelah kiri, klik ikon **3 titik (⋮)** → **Settings and sharing**.
3. Tatal ke bawah ke bahagian **Integrate calendar**.
4. Salin pautan **"Secret address in iCal format"** (berakhir dengan `.ics`).
5. Buka **`/admin` → Tetapan & Google Cal**, tampal pautan tersebut ke dalam kotak *Pautan iCal*, dan klik **Simpan Semua Tetapan**.
6. Acara Google Calendar akan diselaraskan secara automatik setiap 15 minit (atau klik **Sync Google Calendar** bila-bila masa).

---

## Menjalankan Secara Lokal (Ujian di PC / Linux)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Kemudian buka:
- Paparan TV: `http://localhost:8000/`
- Panel Admin: `http://localhost:8000/admin`

Untuk menjalankan ujian automatik:
```bash
python3 -m unittest discover -s tests -v
```
