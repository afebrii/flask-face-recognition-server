from flask import Blueprint, request, jsonify
from app.models.class_models import Kelas, MahasiswaKelas
from app.models.user_models import Mahasiswa
from app.models.attendance_models import Presensi
from app.models.class_models import KelasMataKuliah
from app.routes.auth import token_required
from app import db

classes_bp = Blueprint('classes', __name__, url_prefix='/api/classes')

# -------------------- CREATE CLASS ---------------------
@classes_bp.route('/create', methods=['POST'])
@token_required
def create_class(current_user):
    try:
        data = request.get_json()
        if not data:
            return jsonify({'message': 'No data provided'}), 400
            
        new_class = Kelas(
            nama_kelas   = data['nama_kelas'],
            semester     = data['semester'],
            tahun_ajaran = data['tahun_ajaran']
        )
        db.session.add(new_class)
        db.session.commit()
        return jsonify({'message': 'Kelas berhasil dibuat!'}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': f'Error creating class: {str(e)}'}), 500

# -------------------- GET ALL CLASSES AND STUDENTS ---------------------
@classes_bp.route('/all', methods=['GET'])
@token_required
def get_all_classes(current_user):
    try:
        all_classes = Kelas.query.all()
        output = []
        
        for k in all_classes:
            # Hitung jumlah mahasiswa di kelas ini
            total_mahasiswa = MahasiswaKelas.query.filter_by(kelas_id=k.id).count()
            
            output.append({
                'id'           : k.id,
                'nama_kelas'   : k.nama_kelas,
                'semester'     : k.semester,
                'tahun_ajaran' : k.tahun_ajaran,
                'total_mahasiswa': total_mahasiswa,
                'created_at'   : k.created_at.isoformat() if k.created_at else None
            })
            
        return jsonify({'classes': output}), 200
    except Exception as e:
        return jsonify({'message': f'Error fetching classes: {str(e)}'}), 500

# -------------------- GET SINGLE CLASS ---------------------
@classes_bp.route('/<int:class_id>', methods=['GET'])
@token_required
def get_class_by_id(current_user, class_id):
    try:
        kelas = Kelas.query.get(class_id)
        if not kelas:
            return jsonify({'message': 'Kelas tidak ditemukan'}), 404

        return jsonify({
            'id'           : kelas.id,
            'nama_kelas'   : kelas.nama_kelas,
            'semester'     : kelas.semester,
            'tahun_ajaran' : kelas.tahun_ajaran,
            'created_at'   : kelas.created_at.isoformat() if kelas.created_at else None
        }), 200
    except Exception as e:
        return jsonify({'message': f'Error fetching class: {str(e)}'}), 500

# -------------------- UPDATE CLASS ---------------------
@classes_bp.route('/<int:class_id>', methods=['PUT'])
@token_required
def update_class(current_user, class_id):
    try:
        kelas = Kelas.query.get(class_id)
        if not kelas:
            return jsonify({'message': 'Kelas tidak ditemukan'}), 404

        data = request.get_json()
        if not data:
            return jsonify({'message': 'No data provided'}), 400
            
        kelas.nama_kelas   = data.get('nama_kelas', kelas.nama_kelas)
        kelas.semester     = data.get('semester', kelas.semester)
        kelas.tahun_ajaran = data.get('tahun_ajaran', kelas.tahun_ajaran)
        db.session.commit()
        return jsonify({'message': 'Kelas berhasil diperbarui'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': f'Error updating class: {str(e)}'}), 500

# -------------------- DELETE CLASS ---------------------
@classes_bp.route('/<int:class_id>', methods=['DELETE'])
@token_required
def delete_class(current_user, class_id):
    try:
        kelas = Kelas.query.get(class_id)
        if not kelas:
            return jsonify({'message': 'Kelas tidak ditemukan'}), 404

        # Manual deletion untuk memastikan semua data terkait terhapus
        # 1. Hapus semua presensi yang terkait dengan kelas ini
        presensi_records = Presensi.query.filter_by(kelas_id=class_id).all()
        for presensi in presensi_records:
            db.session.delete(presensi)

        # 2. Hapus semua relasi mahasiswa-kelas
        mahasiswa_kelas_records = MahasiswaKelas.query.filter_by(kelas_id=class_id).all()
        for mk in mahasiswa_kelas_records:
            db.session.delete(mk)

        # 3. Hapus semua relasi kelas-mata kuliah
        kelas_matkul_records = KelasMataKuliah.query.filter_by(kelas_id=class_id).all()
        for kmk in kelas_matkul_records:
            db.session.delete(kmk)

        # 4. Terakhir hapus kelas itu sendiri
        db.session.delete(kelas)
        db.session.commit()
        
        return jsonify({'message': 'Kelas berhasil dihapus'}), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"Error deleting class: {str(e)}")  # Debug log
        return jsonify({'message': f'Error deleting class: {str(e)}'}), 500
    
# -------------------- ADD MAHASISWA TO CLASS ---------------------
@classes_bp.route('/<int:class_id>/tambah-mahasiswa', methods=['POST'])
@token_required
def add_student_to_class(current_user, class_id):
    try:
        kelas = Kelas.query.get(class_id)
        if not kelas:
            return jsonify({'message': 'Kelas tidak ditemukan'}), 404

        data = request.get_json()
        if not data:
            return jsonify({'message': 'No data provided'}), 400
            
        mahasiswa_id = data.get('mahasiswa_id')
        if not mahasiswa_id:
            return jsonify({'message': 'mahasiswa_id is required'}), 400
            
        mahasiswa = Mahasiswa.query.get(mahasiswa_id)
        if not mahasiswa:
            return jsonify({'message': 'Mahasiswa tidak ditemukan'}), 404

        exists = MahasiswaKelas.query.filter_by(
            mahasiswa_id=mahasiswa_id,
            kelas_id=class_id
        ).first()
        if exists:
            return jsonify({'message': 'Mahasiswa sudah ada di kelas ini'}), 400

        entry = MahasiswaKelas(mahasiswa_id=mahasiswa_id, kelas_id=class_id)
        db.session.add(entry)
        db.session.commit()
        return jsonify({'message': 'Mahasiswa berhasil ditambahkan ke kelas'}), 201
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': f'Error adding student to class: {str(e)}'}), 500

# -------------------- GET MAHASISWA IN CLASS ---------------------
@classes_bp.route('/<int:class_id>/mahasiswa', methods=['GET'])
@token_required
def get_students_in_class(current_user, class_id):
    try:
        kelas = Kelas.query.get(class_id)
        if not kelas:
            return jsonify({'message': 'Kelas tidak ditemukan'}), 404

        rels = MahasiswaKelas.query.filter_by(kelas_id=class_id).all()
        students = []
        for mkl in rels:
            m = mkl.mahasiswa
            students.append({
                'id'            : m.id,
                'npm'           : m.npm,
                'nama'          : m.nama,
                'email'         : m.email,
                'no_hp'         : m.no_hp,
                'semester'      : m.semester,
                'tahun_ajaran'  : m.tahun_ajaran
            })

        return jsonify({
            'class': {
                'id'         : kelas.id,
                'nama_kelas' : kelas.nama_kelas,
                'semester'   : kelas.semester,
                'tahun_ajaran': kelas.tahun_ajaran
            },
            'students': students,
            'total'   : len(students)
        }), 200
    except Exception as e:
        return jsonify({'message': f'Error fetching students: {str(e)}'}), 500

# -------------------- REMOVE MAHASISWA FROM CLASS ---------------------
@classes_bp.route('/<int:class_id>/mahasiswa/<int:mahasiswa_id>', methods=['DELETE'])
@token_required
def remove_student_from_class(current_user, class_id, mahasiswa_id):
    try:
        kelas = Kelas.query.get(class_id)
        if not kelas:
            return jsonify({'message': 'Kelas tidak ditemukan'}), 404

        rel = MahasiswaKelas.query.filter_by(
            kelas_id=class_id,
            mahasiswa_id=mahasiswa_id
        ).first()
        if not rel:
            return jsonify({'message': 'Mahasiswa tidak ada di kelas ini'}), 404

        db.session.delete(rel)
        db.session.commit()
        return jsonify({'message': 'Mahasiswa berhasil dihapus dari kelas'}), 200
    except Exception as e:
        db.session.rollback()
        return jsonify({'message': f'Error removing student from class: {str(e)}'}), 500

# -------------------- DEBUG ROUTE ---------------------
@classes_bp.route('/debug', methods=['GET'])
@token_required
def debug_classes(current_user):
    return jsonify({
        'message': 'Classes blueprint is working',
        'available_routes': [
            'GET /api/classes/all',
            'GET /api/classes/<int:class_id>',
            'POST /api/classes/create',
            'PUT /api/classes/<int:class_id>',
            'DELETE /api/classes/<int:class_id>',
            'GET /api/classes/<int:class_id>/mahasiswa',
            'POST /api/classes/<int:class_id>/tambah-mahasiswa',
            'DELETE /api/classes/<int:class_id>/mahasiswa/<int:mahasiswa_id>'
        ]
    })

@classes_bp.route('/<int:kelas_id>/mahasiswa/count', methods=['GET'])
@token_required
def get_mahasiswa_count_in_kelas(current_user, kelas_id):
    """Get total count of mahasiswa in a specific kelas"""
    try:
        # Query untuk menghitung total mahasiswa di kelas tertentu
        # Asumsi ada relasi many-to-many antara Kelas dan Mahasiswa
        kelas = Kelas.query.get_or_404(kelas_id)
        
        # Metode 1: Jika ada relasi langsung
        # total_mahasiswa = len(kelas.mahasiswa_list) if hasattr(kelas, 'mahasiswa_list') else 0
        
        # Metode 2: Jika menggunakan tabel junction/pivot
        # total_mahasiswa = db.session.query(KelasHasMahasiswa).filter_by(kelas_id=kelas_id).count()
        
        # Metode 3: Jika mahasiswa memiliki foreign key ke kelas
        total_mahasiswa = Mahasiswa.query.filter_by(kelas_id=kelas_id).count()
        
        return jsonify({
            'success': True,
            'kelas_id': kelas_id,
            'nama_kelas': kelas.nama_kelas,
            'total_mahasiswa': total_mahasiswa
        }), 200
        
    except Exception as e:
        print(f"Error getting mahasiswa count: {str(e)}")
        return jsonify({
            'success': False,
            'message': f'Gagal mengambil jumlah mahasiswa: {str(e)}'
        }), 500
    """Get the total number of students in a specific class."""
    try:
        count = MahasiswaKelas.query.filter_by(kelas_id=kelas_id).count()
        return jsonify({'total_mahasiswa': count}), 200
    except Exception as e:
        return jsonify({'message': f'Error: {str(e)}'}), 500