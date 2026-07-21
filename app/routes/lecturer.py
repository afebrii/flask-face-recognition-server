from flask import Blueprint, request, jsonify, current_app
from werkzeug.security import generate_password_hash
from app.models.user_models import Dosen, Admin
from app.models.subject_models import MataKuliah
from app.models.class_models import KelasMataKuliah
from app.routes.auth import token_required
from app import db
from sqlalchemy.exc import IntegrityError

dosen_bp = Blueprint('dosen', __name__)

# Get all dosen
@dosen_bp.route('/alldosen', methods=['GET', 'OPTIONS'])
@token_required
def get_all_dosen(current_user):
    """
    Mengambil semua data dosen - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat melihat data dosen.'}), 403
        
        # Ambil semua dosen dari database
        dosen_list = Dosen.query.all()
        
        # Format data untuk response
        dosen_data = []
        for dosen in dosen_list:
            dosen_data.append({
                'id': dosen.id,
                'nama': dosen.nama,
                'email': dosen.email,
                'nidn': dosen.nidn,
                'no_hp': dosen.no_hp,
                'created_at': dosen.created_at.isoformat() if hasattr(dosen, 'created_at') else None
            })
        
        return jsonify({
            'message': 'Data dosen berhasil diambil',
            'data': dosen_data,
            'total': len(dosen_data)
        }), 200
        
    except Exception as e:
        print(f"Error getting dosen: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat mengambil data dosen'}), 500

# Add new dosen
@dosen_bp.route('/', methods=['POST', 'OPTIONS'])
@token_required
def add_dosen(current_user):
    """
    Menambahkan dosen baru - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat menambah dosen.'}), 403
        
        data = request.get_json()
        
        # Validasi input
        required_fields = ['nama', 'email', 'nidn', 'password']
        for field in required_fields:
            if not data.get(field):
                return jsonify({'message': f'Field {field} wajib diisi'}), 400
        
        # Cek apakah email sudah ada
        existing_dosen = Dosen.query.filter_by(email=data['email']).first()
        if existing_dosen:
            return jsonify({'message': 'Email sudah terdaftar'}), 400
        
        # Cek apakah NIDN sudah ada
        existing_nidn = Dosen.query.filter_by(nidn=data['nidn']).first()
        if existing_nidn:
            return jsonify({'message': 'NIDN sudah terdaftar'}), 400
        
        # Hash password
        hashed_password = generate_password_hash(data['password'], method='pbkdf2:sha256')
        
        # Buat dosen baru
        new_dosen = Dosen(
            nama=data['nama'],
            email=data['email'],
            nidn=data['nidn'],
            no_hp=data.get('no_hp'),  # Optional field
            password=hashed_password
        )
        
        db.session.add(new_dosen)
        db.session.commit()
        
        print(f"Admin {current_user.username} added new dosen: {new_dosen.nama}")
        
        return jsonify({
            'message': 'Dosen berhasil ditambahkan',
            'data': {
                'id': new_dosen.id,
                'nama': new_dosen.nama,
                'email': new_dosen.email,
                'nidn': new_dosen.nidn,
                'no_hp': new_dosen.no_hp
            }
        }), 201
        
    except IntegrityError as e:
        db.session.rollback()
        print(f"Integrity error: {str(e)}")
        return jsonify({'message': 'Data yang dimasukkan tidak valid atau sudah ada'}), 400
    except Exception as e:
        db.session.rollback()
        print(f"Error adding dosen: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat menambah dosen'}), 500

# Update dosen (hanya admin yang bisa akses) - FIXED ROUTE
@dosen_bp.route('/<int:dosen_id>', methods=['PUT', 'OPTIONS'])
@token_required
def update_dosen(current_user, dosen_id):
    """
    Update data dosen - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat mengubah data dosen.'}), 403
        
        dosen = Dosen.query.get_or_404(dosen_id)
        data = request.get_json()
        
        # Update fields yang diberikan
        if 'nama' in data:
            dosen.nama = data['nama']
        if 'email' in data:
            # Cek apakah email baru sudah digunakan oleh dosen lain
            existing_dosen = Dosen.query.filter_by(email=data['email']).first()
            if existing_dosen and existing_dosen.id != dosen_id:
                return jsonify({'message': 'Email sudah digunakan oleh dosen lain'}), 400
            dosen.email = data['email']
        if 'nidn' in data:
            # Cek apakah NIDN baru sudah digunakan oleh dosen lain
            existing_nidn = Dosen.query.filter_by(nidn=data['nidn']).first()
            if existing_nidn and existing_nidn.id != dosen_id:
                return jsonify({'message': 'NIDN sudah digunakan oleh dosen lain'}), 400
            dosen.nidn = data['nidn']
        if 'no_hp' in data:
            dosen.no_hp = data['no_hp']
        if 'password' in data:
            dosen.password = generate_password_hash(data['password'], method='pbkdf2:sha256')
        
        db.session.commit()
        
        print(f"Admin {current_user.username} updated dosen: {dosen.nama}")
        
        return jsonify({
            'message': 'Data dosen berhasil diperbarui',
            'data': {
                'id': dosen.id,
                'nama': dosen.nama,
                'email': dosen.email,
                'nidn': dosen.nidn,
                'no_hp': dosen.no_hp
            }
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"Error updating dosen: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat mengubah data dosen'}), 500

# Delete dosen
@dosen_bp.route('/<int:dosen_id>', methods=['DELETE', 'OPTIONS'])
@token_required
def delete_dosen(current_user, dosen_id):
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat menghapus dosen.'}), 403
        
        dosen = Dosen.query.get_or_404(dosen_id)
        dosen_name = dosen.nama
        
        kelas_mata_kuliah_list = KelasMataKuliah.query.join(MataKuliah).filter(MataKuliah.dosen_id == dosen_id).all()
        for kmk in kelas_mata_kuliah_list:
            db.session.delete(kmk)

        mata_kuliah_list = MataKuliah.query.filter_by(dosen_id=dosen_id).all()
        for mata_kuliah in mata_kuliah_list:
            db.session.delete(mata_kuliah)
        
        # Baru hapus dosen
        db.session.delete(dosen)
        db.session.commit()
        
        print(f"Admin {current_user.username} deleted dosen: {dosen_name}")
        
        return jsonify({
            'message': f'Dosen {dosen_name} berhasil dihapus'
        }), 200
        
    except Exception as e:
        db.session.rollback()
        print(f"Error deleting dosen: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat menghapus dosen'}), 500
    
# Get single dosen
@dosen_bp.route('/<int:dosen_id>', methods=['GET', 'OPTIONS'])
@token_required
def get_dosen(current_user, dosen_id):
    """
    Mengambil data dosen berdasarkan ID - hanya admin yang bisa akses
    """
    # Handle preflight request
    if request.method == 'OPTIONS':
        return jsonify({'message': 'OK'}), 200
    
    try:
        # Cek apakah user adalah admin
        if not hasattr(current_user, 'username'):
            return jsonify({'message': 'Akses ditolak. Hanya admin yang dapat melihat data dosen.'}), 403
        
        dosen = Dosen.query.get_or_404(dosen_id)
        
        return jsonify({
            'message': 'Data dosen berhasil diambil',
            'data': {
                'id': dosen.id,
                'nama': dosen.nama,
                'email': dosen.email,
                'nidn': dosen.nidn,
                'no_hp': dosen.no_hp,
                'created_at': dosen.created_at.isoformat() if hasattr(dosen, 'created_at') else None
            }
        }), 200
        
    except Exception as e:
        print(f"Error getting dosen: {str(e)}")
        return jsonify({'message': 'Terjadi kesalahan saat mengambil data dosen'}), 500