# AI-Powered Student Attendance System - Backend (Flask)

Project ini merupakan backend untuk aplikasi **Sistem Presensi Mahasiswa Berbasis Web dengan Pengenalan Wajah (Face Recognition) Real-Time**. Dikembangkan sebagai project **Tugas Akhir / Skripsi** untuk mengotomatisasi absensi kelas menggunakan teknologi *Computer Vision*.

---

## 🚀 Fitur Utama
* **Real-Time Face Detection**: Mendeteksi letak wajah mahasiswa di frame kamera menggunakan model **YOLOv11-face**.
* **Face Verification (Matching)**: Mencocokkan wajah mahasiswa dengan database menggunakan library **DeepFace**.
* **Real-Time Communication**: Transmisi frame video dan log status absensi menggunakan **Flask-SocketIO** (WebSockets).
* **Database Management**: Manajemen relasional database mahasiswa, dosen, kelas, mata kuliah, dan logs kehadiran menggunakan **Flask-SQLAlchemy** (MySQL).
* **Role-Based API**: Endpoint API terpisah untuk akses Admin dan Dosen.

---

## 🛠️ Tech Stack
* **Language**: Python 3.11+
* **Framework**: Flask
* **ORM**: Flask-SQLAlchemy (MySQL)
* **Real-time**: Flask-SocketIO (WebSockets)
* **AI & Computer Vision**: 
  * OpenCV (Image Processing)
  * DeepFace (Face Identification)
  * Ultralytics YOLOv11 (Face Detection)

---

## 📋 Prasyarat
Sebelum menjalankan, pastikan Anda telah menginstal:
* Python 3.11 atau versi di atasnya
* MySQL Server (XAMPP / Laragon / MySQL Service)

---

## 🔧 Instalasi dan Cara Menjalankan

1. **Masuk ke direktori server**:
   ```bash
   cd server
   ```

2. **Buat dan aktifkan Virtual Environment**:
   ```bash
   # Membuat venv baru
   python -m venv .venv-windows
   
   # Aktivasi (Windows PowerShell)
   .\.venv-windows\Scripts\Activate.ps1
   ```

3. **Instal seluruh dependensi**:
   ```bash
   pip install -r requirements.txt
   ```

4. **Konfigurasi Database**:
   * Buat database baru bernama `sistem_absensi_mahasiswa` di MySQL.
   * Import file dump database `sistem_absensi_mahasiswa.sql` ke database tersebut.
   * Buat file `.env` di root folder `server/` dan sesuaikan URL koneksi database:
     ```env
     SECRET_KEY=kunci-rahasia-anda
     DATABASE_URL=mysql+pymysql://username:password@localhost/sistem_absensi_mahasiswa
     ```

5. **Jalankan Server Backend**:
   * **PowerShell**:
     ```powershell
     $env:FLASK_APP="app:create_app"
     flask run --port=5000 --host=0.0.0.0
     ```
   * **CMD**:
     ```cmd
     set FLASK_APP=app:create_app
     flask run --port=5000 --host=0.0.0.0
     ```

---

## 📁 Struktur Folder Utama
```
server/
├── app/
│   ├── models/        # Model database (SQLAlchemy)
│   ├── routes/        # Endpoint API & logika Socket.IO (termasuk Face Scan & Liveness)
│   └── __init__.py    # Inisialisasi aplikasi Flask & Blueprints
├── data/              # Menyimpan file embeddings wajah (.pkl)
├── uploads/           # Folder penyimpanan foto pendaftaran wajah mahasiswa
├── app.py             # Entrypoint server lokal
├── config.py          # Konfigurasi aplikasi
└── requirements.txt   # File daftar library dependensi
```
