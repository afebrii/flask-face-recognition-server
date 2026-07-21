from flask import Blueprint, request, jsonify, current_app
from app.models.user_models import Mahasiswa, Admin
from app.models.class_models import MahasiswaKelas
from app.models.user_models import WajahMahasiswa
from app.routes.auth import token_required
from app import db
from sqlalchemy.exc import IntegrityError

mahasiswa_bp = Blueprint('mahasiswa', __name__)

# Get all mahasiswa (hanya admin yang bisa akses)
@mahasiswa_bp.route('/allmahasiswa', methods=['GET', 'OPTIONS'])
@token_required
def get_all_mahasiswa(current_user):
    """
    Mengambil semua data mahasiswa - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat melihat data mahasiswa.'}), 403
        
        # Ambil semua mahasiswa dari database
        mahasiswa_list = Mahasiswa.query.all()
        
        # Format data untuk response
        mahasiswa_data = []
        for mahasiswa in mahasiswa_list:
            mahasiswa_data.append({
                'id': mahasiswa.id,
                'nama': mahasiswa.nama,
                'npm': mahasiswa.npm,
                'email': mahasiswa.email,
                'jurusan': getattr(mahasiswa, 'jurusan', '-'),
                'no_hp': mahasiswa.no_hp,
                'semester': mahasiswa.semester,
                'tahun_ajaran': mahasiswa.tahun_ajaran,
                'selected_wajah_id': mahasiswa.selected_wajah_id,
                'created_at': mahasiswa.created_at.isoformat() if hasattr(mahasiswa, 'created_at') else None
            })
        
        return jsonify({
            'message': 'Data mahasiswa berhasil diambil',
            'data': mahasiswa_data,
            'total': len(mahasiswa_data)
        }), 200
        
    except Exception as e:
        print(f"Error getting mahasiswa: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat mengambil data mahasiswa'}), 500

# Add new mahasiswa (hanya admin yang bisa akses)
@mahasiswa_bp.route('/', methods=['POST', 'OPTIONS'])
@token_required
def add_mahasiswa(current_user):
    """
    Menambahkan mahasiswa baru - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat menambah mahasiswa.'}), 403
        
        data = request.get_json()
        
        # Validasi input - PERBAIKAN: sesuaikan dengan field yang ada di database
        required_fields = ['nama', 'npm', 'semester', 'tahun_ajaran']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'message': f'Field {field} wajib diisi'}), 400
        
        # Cek apakah email sudah ada (jika email diisi)
        if data.get('email'):
            existing_email = Mahasiswa.query.filter_by(email=data['email']).first()
            if existing_email:
                return jsonify({'message': 'Email sudah terdaftar'}), 400
        
        # Cek apakah NPM sudah ada
        existing_npm = Mahasiswa.query.filter_by(npm=data['npm']).first()
        if existing_npm:
            return jsonify({'message': 'NPM sudah terdaftar'}), 400
        
        # Buat mahasiswa baru
        new_mahasiswa = Mahasiswa(
            nama=data['nama'],
            npm=data['npm'],
            email=data.get('email'),
            no_hp=data.get('no_hp'),
            semester=data['semester'],
            tahun_ajaran=data['tahun_ajaran']
        )
        
        db.session.add(new_mahasiswa)
        db.session.commit()
        
        print(f"Admin {current_user.username} added new mahasiswa: {new_mahasiswa.nama}")
        
        return jsonify({
            'message': 'Mahasiswa berhasil ditambahkan',
            'data': {
                'id': new_mahasiswa.id,
                'nama': new_mahasiswa.nama,
                'npm': new_mahasiswa.npm,
                'email': new_mahasiswa.email,
                'no_hp': new_mahasiswa.no_hp,
                'semester': new_mahasiswa.semester,
                'tahun_ajaran': new_mahasiswa.tahun_ajaran
            }
        }), 201
        
    except IntegrityError as e:
        db.session.rollback()
        print(f"Integrity error: {str(e)}")
        return jsonify({'message': 'Data yang dimasukkan tidak valid atau sudah ada'}), 400
    except Exception as e:
        db.session.rollback()
        print(f"Error adding mahasiswa: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat menambah mahasiswa'}), 500

# Update mahasiswa (hanya admin yang bisa akses)
@mahasiswa_bp.route('/<int:mahasiswa_id>', methods=['PUT', 'OPTIONS'])
@token_required
def update_mahasiswa(current_user, mahasiswa_id):
    """
    Update data mahasiswa - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat mengubah data mahasiswa.'}), 403
        
        mahasiswa = Mahasiswa.query.get_or_404(mahasiswa_id)
        data = request.get_json()
        
        # Update fields yang diberikan
        if 'nama' in data:
            mahasiswa.nama = data['nama']
        if 'npm' in data:
            # Cek apakah NPM baru sudah digunakan oleh mahasiswa lain
            existing_npm = Mahasiswa.query.filter_by(npm=data['npm']).first()
            if existing_npm and existing_npm.id != mahasiswa_id:
                return jsonify({'message': 'NPM sudah digunakan oleh mahasiswa lain'}), 400
            mahasiswa.npm = data['npm']
        if 'email' in data:
            # Cek apakah email baru sudah digunakan oleh mahasiswa lain
            existing_email = Mahasiswa.query.filter_by(email=data['email']).first()
            if existing_email and existing_email.id != mahasiswa_id:
                return jsonify({'message': 'Email sudah digunakan oleh mahasiswa lain'}), 400
            mahasiswa.email = data['email']
        if 'no_hp' in data:
            mahasiswa.no_hp = data['no_hp']
        if 'semester' in data:
            mahasiswa.semester = data['semester']
        if 'tahun_ajaran' in data:
            mahasiswa.tahun_ajaran = data['tahun_ajaran']
        
        db.session.commit()
        
        print(f"Admin {current_user.username} updated mahasiswa: {mahasiswa.nama}")
        
        return jsonify({
            'message': 'Data mahasiswa berhasil diperbarui',
            'data': {
                'id': mahasiswa.id,
                'nama': mahasiswa.nama,
                'npm': mahasiswa.npm,
                'email': mahasiswa.email,
                'no_hp': mahasiswa.no_hp,
                'semester': mahasiswa.semester,
                'tahun_ajaran': mahasiswa.tahun_ajaran
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"Error updating mahasiswa: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat mengubah data mahasiswa'}), 500

# Delete mahasiswa (hanya admin yang bisa akses)
@mahasiswa_bp.route('/<int:mahasiswa_id>', methods=['DELETE', 'OPTIONS'])
@token_required
def delete_mahasiswa(current_user, mahasiswa_id):
    """
    Hapus mahasiswa - hanya admin yang bisa akses
    """
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200

    try:
        # Validasi hanya admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat menghapus mahasiswa.'}), 403

        mahasiswa = Mahasiswa.query.get_or_404(mahasiswa_id)
        mahasiswa_name = mahasiswa.nama

        # Import Presensi model (tambahkan di bagian atas file)
        from app.models.attendance_models import Presensi  # Sesuaikan dengan path model Anda

        # 1. Set NULL selected_wajah_id (foreign key constraint fix)
        mahasiswa.selected_wajah_id = None
        db.session.flush()

        # 2. Hapus semua record presensi terkait mahasiswa ini
        Presensi.query.filter_by(mahasiswa_id=mahasiswa_id).delete()

        # 3. Hapus semua relasi mahasiswa_kelas
        MahasiswaKelas.query.filter_by(mahasiswa_id=mahasiswa_id).delete()

        # 4. Hapus semua data wajah mahasiswa terkait
        WajahMahasiswa.query.filter_by(mahasiswa_id=mahasiswa_id).delete()

        # 5. Hapus mahasiswa itu sendiri
        db.session.delete(mahasiswa)

        # Commit semua perubahan
        db.session.commit()

        print(f"Admin {current_user.username} deleted mahasiswa: {mahasiswa_name} and all related data")
        return jsonify({
            'message': f'Mahasiswa {mahasiswa_name} dan semua data terkait berhasil dihapus'
        }), 200

    except Exception as e:
        db.session.rollback()
        print(f"Error deleting mahasiswa: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat menghapus mahasiswa'}), 500

# Get single mahasiswa (hanya admin yang bisa akses)
@mahasiswa_bp.route('/<int:mahasiswa_id>', methods=['GET', 'OPTIONS'])
@token_required
def get_mahasiswa(current_user, mahasiswa_id):
    """
    Mengambil data mahasiswa berdasarkan ID - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat melihat data mahasiswa.'}), 403
        
        mahasiswa = Mahasiswa.query.get_or_404(mahasiswa_id)
        
        return jsonify({
            'message': 'Data mahasiswa berhasil diambil',
            'data': {
                'id': mahasiswa.id,
                'nama': mahasiswa.nama,
                'npm': mahasiswa.npm,
                'email': mahasiswa.email,
                'no_hp': mahasiswa.no_hp,
                'semester': mahasiswa.semester,
                'tahun_ajaran': mahasiswa.tahun_ajaran,
                'created_at': mahasiswa.created_at.isoformat() if hasattr(mahasiswa, 'created_at') else None
            }
        }), 200
        
    except Exception as e:
        print(f"Error getting mahasiswa: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat mengambil data mahasiswa'}), 500