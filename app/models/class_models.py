from app import db

class Kelas(db.Model):
    __tablename__ = 'kelas'
    id = db.Column(db.Integer, primary_key=True)
    nama_kelas = db.Column(db.String(20), nullable=False)
    semester = db.Column(db.Integer, nullable=False)
    tahun_ajaran = db.Column(db.String(10), nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    # Relationships
    mahasiswa_kelas = db.relationship(
        'MahasiswaKelas',
        back_populates='kelas',
        cascade='all, delete-orphan'
    )
    kelas_mata_kuliah = db.relationship(
        'KelasMataKuliah',
        back_populates='kelas',
        cascade='all, delete-orphan'
    )

class MahasiswaKelas(db.Model):
    __tablename__ = 'mahasiswa_kelas'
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
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    # Relationships
    mahasiswa = db.relationship(
        'Mahasiswa',
        backref='kelas_mahasiswa'
    )

    kelas = db.relationship('Kelas', back_populates='mahasiswa_kelas')

class KelasMataKuliah(db.Model):
    __tablename__ = 'kelas_mata_kuliah'
    id = db.Column(db.Integer, primary_key=True)
    mata_kuliah_id = db.Column(
        db.Integer,
        db.ForeignKey('mata_kuliah.id', ondelete='CASCADE'),
        nullable=False
    )
    kelas_id = db.Column(
        db.Integer,
        db.ForeignKey('kelas.id', ondelete='CASCADE'),
        nullable=False
    )
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    # Relationships
    mata_kuliah = db.relationship('MataKuliah', back_populates='kelas_mata_kuliah')
    kelas = db.relationship('Kelas', back_populates='kelas_mata_kuliah')