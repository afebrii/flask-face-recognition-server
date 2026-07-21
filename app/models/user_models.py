# app/models/user_models.py
from app import db
import uuid
from datetime import datetime

# -------------------- Admin --------------------
class Admin(db.Model):
    __tablename__ = 'admin'
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

# -------------------- Lecturer --------------------
class Dosen(db.Model):
    __tablename__ = 'dosen'
    id = db.Column(db.Integer, primary_key=True)
    nidn = db.Column(db.String(20), unique=True, nullable=False)
    nama = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=False)
    no_hp = db.Column(db.String(15), nullable=True)
    password = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())
    role = db.Column(db.String(20), default='dosen')

# -------------------- Face Recognition Table --------------------
class WajahMahasiswa(db.Model):
    __tablename__ = 'wajah_mahasiswa'
    id = db.Column(db.Integer, primary_key=True)
    mahasiswa_id = db.Column(db.Integer, nullable=True)
    foto_path = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

# -------------------- Student --------------------
class Mahasiswa(db.Model):
    __tablename__ = 'mahasiswa'
    id = db.Column(db.Integer, primary_key=True)
    npm = db.Column(db.String(20), unique=True, nullable=False)
    nama = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(100), unique=True, nullable=True)
    no_hp = db.Column(db.String(15), nullable=True)
    semester = db.Column(db.Integer, nullable=False)
    tahun_ajaran = db.Column(db.String(10), nullable=False)
    # PERBAIKAN: Foreign key dengan constraint yang benar
    selected_wajah_id = db.Column(
        db.Integer, 
        db.ForeignKey('wajah_mahasiswa.id', ondelete='SET NULL'), 
        nullable=True
    )
    created_at = db.Column(db.DateTime, server_default=db.func.now())
    
    # Relationship ke WajahMahasiswa
    selected_wajah = db.relationship('WajahMahasiswa', foreign_keys=[selected_wajah_id])

    def to_dict(self):
        """Helper method untuk convert object ke dictionary"""
        return {
            'id': self.id,
            'npm': self.npm,
            'nama': self.nama,
            'email': self.email,
            'no_hp': self.no_hp,
            'semester': self.semester,
            'tahun_ajaran': self.tahun_ajaran,
            'selected_wajah_id': self.selected_wajah_id,
            'created_at': self.created_at.isoformat() if self.created_at else None
        }