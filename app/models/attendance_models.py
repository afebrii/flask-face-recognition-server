from app import db
from datetime import datetime

class Presensi(db.Model):
    __tablename__ = 'presensi'

    id = db.Column(db.Integer, primary_key=True)

    mahasiswa_id = db.Column(
        db.Integer, 
        db.ForeignKey('mahasiswa.id', ondelete='CASCADE'), 
        nullable=False
    )
    kelas_id = db.Column(
        db.Integer, 
        db.ForeignKey('kelas.id', ondelete='CASCADE'), 
        nullable=False
    )
    mata_kuliah_id = db.Column(
        db.Integer, 
        db.ForeignKey('mata_kuliah.id', ondelete='CASCADE'), 
        nullable=False
    )

    tanggal = db.Column(db.Date, nullable=False)

    hari = db.Column(db.Enum(
        'Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu'
    ), nullable=False)

    # Diubah dari Enum ke String (VARCHAR) agar lebih fleksibel
    jadwal = db.Column(db.String(20), nullable=False)

    # Tambahan kolom 'pertemuan' (enum 1–16 sebagai string)
    pertemuan = db.Column(db.Enum(
        '1', '2', '3', '4', '5', '6', '7', '8',
        '9', '10', '11', '12', '13', '14', '15', '16'
    ), nullable=False)

    waktu_presensi = db.Column(db.DateTime, nullable=True, default=None)

    status_presensi = db.Column(db.Enum('Present', 'Not Present'), nullable=False, default='Not Present')
    status_kehadiran = db.Column(db.Enum('Hadir', 'Alpha', 'Izin', 'Sakit'), nullable=False, default='Alpha')

    __table_args__ = (
        db.UniqueConstraint(
            'mahasiswa_id', 'kelas_id', 'mata_kuliah_id', 'tanggal', 'pertemuan',
            name='unique_attendance_per_day_per_meeting'
        ),
    )

    mahasiswa = db.relationship('Mahasiswa', backref=db.backref('presensi_records', cascade='all, delete-orphan'))
    kelas = db.relationship('Kelas', backref='presensi_records')
    mata_kuliah = db.relationship('MataKuliah', backref='presensi_records')