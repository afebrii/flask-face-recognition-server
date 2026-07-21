from flask import Blueprint, request, jsonify
from app import db
from app.models.class_models import KelasMataKuliah, Kelas, MahasiswaKelas
from app.routes.auth import token_required

kelas_mata_kuliah_bp = Blueprint('kelas_mata_kuliah', __name__)

def get_user_role(current_user):
    """
    Helper function to get user role from different user types
    """
    # Check if it's Admin object
    if hasattr(current_user, '__tablename__') and current_user.__tablename__ == 'admin':
        return 'admin'
    # Check if it's Dosen object
    elif hasattr(current_user, '__tablename__') and current_user.__tablename__ == 'dosen':
        return 'dosen'
    # Check if it's Mahasiswa object
    elif hasattr(current_user, '__tablename__') and current_user.__tablename__ == 'mahasiswa':
        return 'mahasiswa'
    # If it has role attribute directly
    elif hasattr(current_user, 'role'):
        return current_user.role
    else:
        return None

@kelas_mata_kuliah_bp.route('/all', methods=['GET'])
@token_required
def get_all_kelas_mata_kuliah(current_user):
    """
    Get semua relasi kelas-mata kuliah
    Digunakan untuk mendapatkan kelas_mata_kuliah_id di frontend
    """
    try:
        user_role = get_user_role(current_user)
        
        # Filter berdasarkan role
        query = KelasMataKuliah.query
        
        # Jika dosen, hanya tampilkan mata kuliah yang dia ampu
        if user_role == 'dosen':
            query = query.join(KelasMataKuliah.mata_kuliah).filter_by(dosen_id=current_user.id)
        
        kelas_mata_kuliah_list = query.all()
        
        result = []
        for kmk in kelas_mata_kuliah_list:
            result.append({
                'id': kmk.id,
                'mata_kuliah_id': kmk.mata_kuliah_id,
                'kelas_id': kmk.kelas_id,
                'mata_kuliah': {
                    'id': kmk.mata_kuliah.id,
                    'kode': kmk.mata_kuliah.kode,
                    'nama': kmk.mata_kuliah.nama,
                    'sks': kmk.mata_kuliah.sks,
                    'semester': kmk.mata_kuliah.semester,
                    'tahun_ajaran': kmk.mata_kuliah.tahun_ajaran,
                    'dosen_id': kmk.mata_kuliah.dosen_id
                },
                'kelas': {
                    'id': kmk.kelas.id,
                    'nama_kelas': kmk.kelas.nama_kelas,
                    'semester': kmk.kelas.semester,
                    'tahun_ajaran': kmk.kelas.tahun_ajaran
                },
                'created_at': kmk.created_at.isoformat() if kmk.created_at else None
            })

        return jsonify({
            'success': True,
            'kelas_mata_kuliah': result,
            'total': len(result)
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting kelas mata kuliah: {str(e)}'
        }), 500

@kelas_mata_kuliah_bp.route('/<int:kmk_id>', methods=['GET'])
@token_required
def get_kelas_mata_kuliah_by_id(current_user, kmk_id):
    """
    Get kelas mata kuliah by ID
    """
    try:
        kmk = KelasMataKuliah.query.get(kmk_id)
        if not kmk:
            return jsonify({
                'success': False,
                'message': 'Kelas mata kuliah tidak ditemukan'
            }), 404

        user_role = get_user_role(current_user)
        
        # Validasi akses untuk dosen
        if user_role == 'dosen' and kmk.mata_kuliah.dosen_id != current_user.id:
            return jsonify({
                'success': False,
                'message': 'Tidak memiliki akses'
            }), 403

        result = {
            'id': kmk.id,
            'mata_kuliah_id': kmk.mata_kuliah_id,
            'kelas_id': kmk.kelas_id,
            'mata_kuliah': {
                'id': kmk.mata_kuliah.id,
                'kode': kmk.mata_kuliah.kode,
                'nama': kmk.mata_kuliah.nama,
                'sks': kmk.mata_kuliah.sks,
                'semester': kmk.mata_kuliah.semester,
                'tahun_ajaran': kmk.mata_kuliah.tahun_ajaran,
                'dosen_id': kmk.mata_kuliah.dosen_id
            },
            'kelas': {
                'id': kmk.kelas.id,
                'nama_kelas': kmk.kelas.nama_kelas,
                'semester': kmk.kelas.semester,
                'tahun_ajaran': kmk.kelas.tahun_ajaran
            },
            'created_at': kmk.created_at.isoformat() if kmk.created_at else None
        }

        return jsonify({
            'success': True,
            'kelas_mata_kuliah': result
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting kelas mata kuliah: {str(e)}'
        }), 500

@kelas_mata_kuliah_bp.route('/mata-kuliah/<string:kode>/kelas/<int:kelas_id>', methods=['GET'])
@token_required
def get_kelas_mata_kuliah_by_kode_and_kelas(current_user, kode, kelas_id):
    """
    Get kelas mata kuliah by mata kuliah kode and kelas ID
    """
    try:
        kmk = KelasMataKuliah.query.join(KelasMataKuliah.mata_kuliah).filter_by(kode=kode).filter(KelasMataKuliah.kelas_id == kelas_id).first()
        
        if not kmk:
            return jsonify({
                'success': False,
                'message': 'Kelas mata kuliah tidak ditemukan'
            }), 404

        user_role = get_user_role(current_user)
        
        # Validasi akses untuk dosen
        if user_role == 'dosen' and kmk.mata_kuliah.dosen_id != current_user.id:
            return jsonify({
                'success': False,
                'message': 'Tidak memiliki akses'
            }), 403

        result = {
            'id': kmk.id,
            'mata_kuliah_id': kmk.mata_kuliah_id,
            'kelas_id': kmk.kelas_id,
            'mata_kuliah': {
                'id': kmk.mata_kuliah.id,
                'kode': kmk.mata_kuliah.kode,
                'nama': kmk.mata_kuliah.nama,
                'sks': kmk.mata_kuliah.sks,
                'semester': kmk.mata_kuliah.semester,
                'tahun_ajaran': kmk.mata_kuliah.tahun_ajaran,
                'dosen_id': kmk.mata_kuliah.dosen_id
            },
            'kelas': {
                'id': kmk.kelas.id,
                'nama_kelas': kmk.kelas.nama_kelas,
                'semester': kmk.kelas.semester,
                'tahun_ajaran': kmk.kelas.tahun_ajaran
            },
            'created_at': kmk.created_at.isoformat() if kmk.created_at else None
        }

        return jsonify({
            'success': True,
            'kelas_mata_kuliah': result
        }), 200

    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'Error getting kelas mata kuliah: {str(e)}'
        }), 500
        
@kelas_mata_kuliah_bp.route('/<int:kelas_mata_kuliah_id>/mahasiswa/count', methods=['GET'])
@token_required
def get_mahasiswa_count_in_kelas_mata_kuliah(current_user, kelas_mata_kuliah_id):
    """Get total mahasiswa count in specific kelas mata kuliah"""
    try:
        print(f"🔍 Received request for kelas_mata_kuliah_id: {kelas_mata_kuliah_id}")
        
        # Cari kelas mata kuliah
        kelas_mata_kuliah = KelasMataKuliah.query.filter_by(id=kelas_mata_kuliah_id).first()
        if not kelas_mata_kuliah:
            print(f"❌ Kelas mata kuliah with ID {kelas_mata_kuliah_id} not found")
            return jsonify({
                'success': False,
                'message': 'Kelas mata kuliah tidak ditemukan'
            }), 404
        
        print(f"✅ Found kelas_mata_kuliah: {kelas_mata_kuliah.id}")
        kelas_id = kelas_mata_kuliah.kelas_id
        print(f"🔍 Associated kelas_id: {kelas_id}")
        
        # Cari kelas
        kelas = Kelas.query.filter_by(id=kelas_id).first()
        if not kelas:
            print(f"❌ Kelas with ID {kelas_id} not found")
            return jsonify({
                'success': False,
                'message': 'Kelas tidak ditemukan'
            }), 404
        
        print(f"✅ Found kelas: {kelas.nama_kelas}")
        
        # Import model yang diperlukan
        from app.models.user_models import Mahasiswa
        
        # Hitung total mahasiswa menggunakan join dengan MahasiswaKelas
        total_mahasiswa = 0
        
        try:
            # Method 1: Using join with MahasiswaKelas table
            total_mahasiswa = db.session.query(db.func.count(Mahasiswa.id)).join(
                MahasiswaKelas, Mahasiswa.id == MahasiswaKelas.mahasiswa_id
            ).filter(MahasiswaKelas.kelas_id == kelas_id).scalar()
            
            print(f"📊 Method 1 - Join query: {total_mahasiswa}")
            
        except Exception as e:
            print(f"⚠️ Method 1 failed: {e}")
            
            try:
                # Method 2: Direct query on MahasiswaKelas table
                total_mahasiswa = MahasiswaKelas.query.filter_by(kelas_id=kelas_id).count()
                print(f"📊 Method 2 - MahasiswaKelas count: {total_mahasiswa}")
                
            except Exception as e2:
                print(f"⚠️ Method 2 failed: {e2}")
                
                try:
                    # Method 3: Using relationship if available
                    if hasattr(kelas, 'mahasiswa_kelas'):
                        total_mahasiswa = len(kelas.mahasiswa_kelas)
                        print(f"📊 Method 3 - Relationship: {total_mahasiswa}")
                    
                except Exception as e3:
                    print(f"⚠️ Method 3 failed: {e3}")
        
        print(f"📊 Final total_mahasiswa: {total_mahasiswa}")
        
        return jsonify({
            'success': True,
            'kelas_mata_kuliah_id': kelas_mata_kuliah_id,
            'kelas_id': kelas_id,
            'total_mahasiswa': total_mahasiswa,
            'debug_info': {
                'kelas_nama': kelas.nama_kelas if kelas else None,
                'mata_kuliah_nama': kelas_mata_kuliah.mata_kuliah.nama if kelas_mata_kuliah and kelas_mata_kuliah.mata_kuliah else None
            }
        }), 200
        
    except Exception as e:
        print(f"❌ Error getting mahasiswa count: {str(e)}")
        import traceback
        print(f"💥 Traceback: {traceback.format_exc()}")
        return jsonify({
            'success': False,
            'message': f'Gagal mengambil jumlah mahasiswa: {str(e)}'
        }), 500
        