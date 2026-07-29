# AudioGrab


<img width="1203" height="616" alt="image" src="https://github.com/user-attachments/assets/d67e7a28-b79b-464a-88b0-0076c989aabf" />


Aplikasi desktop Windows untuk mengunduh audio dari platform streaming (YouTube, YouTube Music, SoundCloud, Bandcamp, Vimeo, Twitch, Dailymotion) langsung dari browser, lewat GUI lokal dan ekstensi Chrome pendamping.

AudioGrab **tidak melakukan re-encode** — file diambil apa adanya dari stream asli yang disediakan platform (mis. Opus 160kbps dari YouTube, AAC 256kbps dari YouTube Music, MP3 asli dari SoundCloud).

> ⚠️ Gunakan hanya untuk konten yang kamu punya hak untuk mengunduhnya (lisensi terbuka, milik sendiri, atau mengizinkan unduhan pribadi). Menghormati hak cipta dan Ketentuan Layanan tiap platform adalah tanggung jawab pengguna.

---

## Arsitektur

```
┌─────────────────────┐     HTTP (localhost)     ┌──────────────────────────┐
│  Chrome Extension    │ ────────────────────────▶│   FastAPI Local Server   │
│  (popup + content.js)│ ◀──────────────────────── │   (server.py, port 7478+)│
└─────────────────────┘        status/health      └────────────┬─────────────┘
                                                                  │
                                                       ┌──────────▼─────────────┐
                                                       │   Download Manager      │
                                                       │   (downloader.py)       │
                                                       │   - queue + worker pool │
                                                       │   - auto-retry w/backoff│
                                                       │   - wraps yt-dlp        │
                                                       └──────────┬─────────────┘
                                                                  │
                                                       ┌──────────▼─────────────┐
                                                       │   Desktop GUI           │
                                                       │   (gui.py, CustomTkinter)│
                                                       └─────────────────────────┘
```

- **`extension/`** — Manifest V3 Chrome extension. Mendeteksi URL audio di tab aktif, mengirim permintaan unduh ke server lokal (port 7478–7482, auto-failover jika port terpakai).
- **`server.py`** — Server FastAPI lokal (`127.0.0.1` saja, tidak diekspos ke jaringan) yang menerima permintaan dari extension dan meneruskannya ke `DownloadManager`.
- **`downloader.py`** — Inti logika: antrean unduhan dengan worker pool paralel, klasifikasi error (retryable vs permanent) dengan backoff eksponensial, dan pembungkus proses `yt-dlp`.
- **`gui.py`** — Antarmuka desktop (CustomTkinter, dark theme) untuk memantau progres unduhan secara real-time.
- **`tray.py`** — Ikon system tray agar aplikasi tetap berjalan di background.
- **`main.py`** — Entry point, dengan single-instance lock (mencegah proses ganda) dan pembersihan proses "zombie".

## Prasyarat

| Kebutuhan | Keterangan |
|---|---|
| Windows 10/11 | GUI dan `.bat` script ditulis khusus untuk Windows |
| [Python 3.10+](https://python.org) | Centang **"Add Python to PATH"** saat instalasi |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) | Mesin unduh utama — `install.bat` akan memasangnya otomatis jika belum ada |
| Google Chrome / Chromium | Untuk ekstensi popup |

## Instalasi & Menjalankan

```bash
git clone https://github.com/<username-kamu>/AudioGrab.git
cd AudioGrab
install.bat
```

`install.bat` akan:
1. Memeriksa Python & yt-dlp
2. Memasang dependensi dari `requirements.txt`
3. Men-generate ikon ekstensi Chrome (`generate_icons.py`)

Setelah itu jalankan aplikasi:

```bash
run.bat
```

atau `run_debug.bat` jika ingin melihat log lengkap di konsol (berguna untuk debugging).

### Memasang ekstensi Chrome

1. Buka `chrome://extensions`
2. Aktifkan **Developer Mode** (kanan atas)
3. Klik **Load unpacked**
4. Pilih folder `extension/` di dalam repo ini

## Struktur Folder

```
AudioGrab/
├── main.py              # Entry point + instance lock
├── server.py             # FastAPI local server
├── downloader.py          # Download queue & yt-dlp wrapper
├── gui.py                 # Desktop GUI (CustomTkinter)
├── tray.py                 # System tray icon
├── config.py                # Konfigurasi persisten (~/.audiograb/config.json)
├── generate_icons.py          # Generator ikon ekstensi
├── requirements.txt            # Dependensi Python
├── install.bat / run.bat / run_debug.bat / kill_zombie.bat
└── extension/                    # Chrome Extension (Manifest V3)
    ├── manifest.json
    ├── background.js
    ├── content.js
    ├── popup.html / popup.js
    └── icons/
```

## Konfigurasi

Pengaturan disimpan otomatis di `~/.audiograb/config.json`, meliputi folder output, port server, jumlah unduhan paralel, dan tema warna aksen. Nilai bawaan didefinisikan di `config.py`.

## Platform yang Didukung

YouTube · YouTube Music · SoundCloud · Bandcamp · Spotify (metadata) · Vimeo · Twitch · Dailymotion — mendukung unduhan tunggal maupun playlist/album.

## Lisensi

[MIT](LICENSE) — bebas digunakan, dimodifikasi, dan didistribusikan ulang dengan mencantumkan atribusi.

## Kontribusi

Pull request dan issue dipersilakan. Untuk perubahan besar, buka issue terlebih dahulu untuk mendiskusikan apa yang ingin diubah.
