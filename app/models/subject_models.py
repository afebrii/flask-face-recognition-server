from app import db

class MataKuliah(db.Model):
    __tablename__ = 'mata_kuliah'

    id = db.Column(db.Integer, primary_key=True)
    kode = db.Column(db.String(20), nullable=False, unique=True)
    nama = db.Column(db.String(100), nullable=False)
    sks = db.Column(db.Integer, nullable=False)
    dosen_id = db.Column(
        db.Integer,
        db.ForeignKey('dosen.id', ondelete='CASCADE'),
        nullable=False
    )
    semester = db.Column(db.Integer, nullable=False)
    tahun_ajaran = db.Column(db.String(10), nullable=False)
    created_at = db.Column(db.DateTime, server_default=db.func.now())

    # Relationships
    dosen = db.relationship('Dosen', backref='mata_kuliah_list')
    kelas_mata_kuliah = db.relationship(
        'KelasMataKuliah',
        back_populates='mata_kuliah',
        cascade='all, delete-orphan'
    )